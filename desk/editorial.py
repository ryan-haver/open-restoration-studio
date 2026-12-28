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


def restore_items(st, ep, results, request):
    """Validate the whole selection before recording a single history entry."""
    from . import casting, treatments
    from .store import amend
    from .core import number, one

    require(request.get("checked") is True and not st.sql(
        "SELECT 1 FROM jobs WHERE episode=? AND state IN ('queued','running','stopping')",
        ep["id"]).fetchone(), "Confirm the change and wait for episode jobs.")
    saved = compare(st, ep, request.get("seq"))
    require(saved["same"], "Restore only on the same reference.")
    selected = request.get("items", [request])
    require(type(selected) is list and 1 <= len(selected) <= 8000, "Select cues or shots to restore.")
    d = ep["draft"]
    rows = {r["id"]: r for r in d["cues"]}
    ranges = {(r["first"],r["end"]): r for r in d["ranges"]}
    stages, seen = set(), set()
    for selection in selected:
        require(type(selection) is dict, "Check each selection.")
        kind = one(selection.get("kind"), ("cue","shot","take"))
        choices = saved["ranges"] if kind == "shot" else saved["cues"]
        index = number(selection.get("index"), 0, len(choices)-1)
        require((kind,index) not in seen, "Select an item only once.")
        seen.add((kind,index))
        item = choices[index]
        if kind == "cue":
            rows[item["id"]] = item
            stages.add("translation")
        elif kind == "shot":
            key = (item["first"], item["end"])
            require(key in ranges, "Shot boundaries have changed.")
            ranges[key] = item
            stages.add("sample")
        else:
            require("items" not in request, "Review performances separately.")
            take = saved["selected"].get(item["id"])
            require(take, "Choose a checkpoint with a selected take.")
            casting.choose_take(st, ep, dict(take, reviewer=request.get("reviewer"), heard=True))
            stages.add("mix")
    if "translation" in stages:
        amend(d, "cues", {"cues":sorted(rows.values(),key=lambda r:r["in"])},results)
        st.invalidate(ep, "translation")
    if "sample" in stages:
        treatments.review_shots(ep, results, {"ranges":list(ranges.values())}, st)
        st.invalidate(ep, "sample")
    if "mix" in stages:
        st.invalidate(ep, "mix")
    receipt = {"point": request["seq"]}
    if "items" in request:
        receipt["items"] = sorted(seen)
    else:
        receipt["kind"], receipt["index"] = next(iter(seen))
    st.update(ep, "restoreItem", receipt)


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
    for key in list(ep["signatures"].get("captions",{})):
        if (current.get("conform") != versions.get("conform") or
                previous.get("captions",{}).get(key) != d.get("captions",{}).get(key)):
            ep["signatures"]["captions"].pop(key)
    if not ep["signatures"].get("captions"):
        ep["signatures"].pop("captions",None)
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
