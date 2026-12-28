"""Transactional edit history. Never copy media, signatures or performer authority."""

import json
import zlib

from . import timeline
from .core import encode, now, require, text

SCHEMA = """
CREATE TABLE IF NOT EXISTS edit_states (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, episode TEXT NOT NULL, stack TEXT NOT NULL,
 label TEXT NOT NULL, rev INTEGER NOT NULL, saved TEXT NOT NULL, detail TEXT NOT NULL,
 payload BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS edit_latest ON edit_states(episode,stack,seq);
"""
ACTIONS = {"moveTiming", "resolveTiming", "undoEdit", "redoEdit", "savePoint", "restorePoint", "deletePoint"}


def describe(a, b):
    return ", ".join(sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k)))


def push(st, ep, stack, label, detail):
    data = {k: ep.get(k, {}) for k in ("draft", "versions", "inspections")}
    cursor = st.sql(
        "INSERT INTO edit_states(episode,stack,label,rev,saved,detail,payload) VALUES(?,?,?,?,?,?,?)",
        ep["id"],
        stack,
        label,
        ep["rev"],
        now(),
        detail,
        zlib.compress(encode(data).encode(), 1),
    )
    if stack != "point":
        st.sql(
            "DELETE FROM edit_states WHERE episode=? AND stack=? AND seq IN "
            "(SELECT seq FROM edit_states WHERE episode=? AND stack=? ORDER BY seq DESC LIMIT -1 OFFSET 30)",
            ep["id"],
            stack,
            ep["id"],
            stack,
        )
    return cursor.lastrowid


def branch(st, ep):
    st.sql("DELETE FROM edit_states WHERE episode=? AND stack='redo'", ep["id"])


def remember(st, before, after, event):
    if event == "history restore":
        return
    detail = describe(before["draft"], after["draft"])
    if (
        detail
        or before["versions"] != after["versions"]
        or before["signatures"] != after["signatures"]
    ):
        branch(st, before)
    if detail and event != "disc title":
        push(st, before, "undo", event, detail)


def summary(st, key):
    def items(stack, limit):
        return [
            dict(r)
            for r in st.sql(
                "SELECT seq,label,saved,detail,rev FROM edit_states WHERE episode=? AND stack=? "
                "ORDER BY seq DESC LIMIT ?",
                key,
                stack,
                limit,
            )
        ]

    return {k: next(iter(items(k, 1)), None) for k in ("undo", "redo")} | {
        "points": items("point", 20)
    }


def compare(st, ep, seq):
    require(type(seq) is int and 0 < seq < 2**63, "Choose a checkpoint.")
    saved = st.sql(
        "SELECT payload FROM edit_states WHERE episode=? AND stack='point' AND seq=?",
        ep["id"],
        seq,
    ).fetchone()
    require(saved, "This checkpoint is no longer available.")
    target = json.loads(zlib.decompress(saved[0]))
    before = target["draft"]
    same = "conform" in ep["versions"] and ep["versions"]["conform"] == target[
        "versions"
    ].get("conform")
    return dict(
        changed=describe(ep["draft"], before),
        same=same,
        cues=before["cues"] if same else [],
        ranges=before["ranges"] if same else [],
        selected=before["selected"] if same else {},
    )


def restore(st, ep, target):
    previous = ep["draft"]
    d = target["draft"]
    current = ep["versions"]
    versions = target["versions"]
    # Keep only approvals that survived continuously on the very same inputs.
    for stage, signature in (
        ("sample", "sample"),
        ("render", "picture"),
        ("language", "language"),
        ("mix", "mix"),
    ):
        if not current.get(stage) or current[stage] != versions.get(stage):
            ep["signatures"].pop(signature, None)
    ep.update(draft=d, versions=versions, inspections=target["inspections"])
    ep.pop("routing", None)
    st.invalidate(ep, "master")
    d["cast"] = {k: v for k, v in d["cast"].items() if previous["cast"].get(k) == v}
    if d.get("bed") != previous.get("bed"):
        d["bed"] = None
        st.invalidate(ep, "mix")
    d["takeRequest"] = None
    d["languageOK"] = bool(d["languageOK"] and ep["signatures"].get("language"))
    prior = previous.get("pendingTiming", {}).get("selected", previous["selected"])
    if d["selected"] != previous["selected"] and d["selected"]:
        # A timing-only undo must not resurrect a prior release or a replaced performance.
        matching = (
            previous["cast"] == d["cast"]
            and versions.get("render") == current.get("render")
            and versions.get("conform") == current.get("conform")
            and timeline.same_recordings(prior, d["selected"])
        )
        if matching and not d["languageOK"]:
            timeline.stage(ep, d["selected"])
        if not matching or not d["languageOK"]:
            d["selected"] = {}
        st.invalidate(ep, "take")
    elif not d["languageOK"] or previous["cast"] != d["cast"] or previous["selected"] != d["selected"]:
        d["selected"] = {}
        st.invalidate(ep, "take")
    if not ep["signatures"].get("mix"):
        d["dub"] = False
    st.results(ep)


def change(st, ep, action, p):
    key = ep["id"]
    require(
        not st.sql(
            "SELECT 1 FROM jobs WHERE episode=? AND state IN ('queued','running','stopping')",
            key,
        ).fetchone(),
        "Wait for the episode jobs to finish first.",
    )
    if action in ("moveTiming", "resolveTiming"):
        require(p.get("checked") is True, "Review the proposed timings first.")
        operation = timeline.apply if action == "moveTiming" else timeline.resolve
        operation(st, ep, p)
        return
    if action == "savePoint":
        label = text(p.get("label"), 64)
        require(
            len(summary(st, key)["points"]) < 20,
            "Remove a checkpoint before saving another.",
        )
        seq = push(st, ep, "point", label, f"{len(ep['draft']['cues'])} cues")
        st.record(ep, "checkpoint", {"seq": seq, "label": label})
        return
    stack = {"undoEdit": "undo", "redoEdit": "redo"}.get(action, "point")
    seq = p.get("seq")
    require(
        type(seq) is int and 0 < seq < 2**63 and p.get("checked") is True,
        "Confirm this edit history change.",
    )
    row = st.sql(
        "SELECT * FROM edit_states WHERE episode=? AND stack=? AND seq=?",
        key,
        stack,
        seq,
    ).fetchone()
    require(
        row and (stack == "point" or summary(st, key)[stack]["seq"] == seq),
        "History changed. Reload the episode.",
    )
    if stack != "point" or action == "deletePoint":
        st.sql("DELETE FROM edit_states WHERE seq=?", seq)
    if action == "deletePoint":
        st.record(ep, "checkpoint removed", {"seq": seq})
        return
    target = json.loads(zlib.decompress(row["payload"]))
    if stack == "point":
        branch(st, ep)
    detail = describe(ep["draft"], target["draft"])
    push(st, ep, "redo" if stack == "undo" else "undo", row["label"], detail)
    restore(st, ep, target)
    st.update(
        ep,
        "history restore",
        {"seq": seq, "from": row["rev"], "action": action, "changed": detail},
    )
