"""Separate localization sidecars bound to the prepared cut and current wording."""

import html
import re

from .core import code, encode, fingerprint, ident, number, one, require, text
from .language import clean

ACTIONS = {"saveCaptions", "approveCaptions", "withdrawCaptions", "removeCaptions"}


def track(raw, clock):
    tag = text(raw.get("tag"), 32)
    require(
        re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", tag),
        "Use a language tag such as en, fr-CA or zh-Hant.",
    )
    name = text(raw.get("name"), 72)
    items = raw.get("events")
    require(
        type(items) is list and 1 <= len(items) <= 6000,
        "Save between one and 6,000 captions.",
    )
    events = []
    for item in items:
        require(type(item) is dict, "Check the caption list.")
        a = number(item.get("start"), clock["lead"], clock["end"] - 1)
        b = number(item.get("end"), a + 1, clock["end"])
        line = clean(item.get("line"))
        require("-->" not in line, "Remove the timing arrow from the caption text.")
        events.append(
            dict(
                start=a,
                end=b,
                line=line,
                position=one(item.get("position"), ("top", "bottom")),
                kind=one(item.get("kind"), ("speech", "sound", "sign")),
            )
        )
    events.sort(key=lambda row: (row["start"], row["end"]))
    return dict(name=name, tag=tag.lower(), events=events)


def warnings(data):
    ends = {}
    issues = []
    for i, row in enumerate(data["events"], 1):
        lane = row["position"]
        if ends.get(lane, 0) > row["start"]:
            issues.append([i, "Overlaps a caption in the same position"])
        ends[lane] = max(ends.get(lane, 0), row["end"])
        lines = row["line"].splitlines()
        if len(lines) > 2 or max(map(len, lines)) > 42:
            issues.append([i, "Check width and line count in the intended player"])
    return issues


def identity(ep, key):
    return fingerprint([ep["versions"]["conform"], ep["draft"]["captions"][key]])


def approved(ep, key):
    decision = ep["signatures"].get("captions", {}).get(key)
    return bool(decision and decision["basis"] == identity(ep, key))


def current(ep, key):
    data = ep["draft"].get("captions", {}).get(ident(key))
    require(data and "conform" in ep["versions"], "Choose a current track.")
    return data


def change(st, ep, results, p, action):
    require("conform" in results, "Prepare the picture reference first.")
    require(
        not st.sql(
            "SELECT 1 FROM jobs WHERE episode=? AND state IN ('queued','running','stopping')",
            ep["id"],
        ).fetchone(),
        "Wait for current work before changing captions.",
    )
    key = p.get("track")
    if key is not None:
        current(ep, key)
    else:
        require(action == "saveCaptions", "Choose an existing track.")
        key = code()
    require(p.get("checked") is True, "Review the caption change first.")
    tracks = ep["draft"].setdefault("captions", {})
    decisions = ep["signatures"].setdefault("captions", {})
    receipt = {"track": key}
    if action == "saveCaptions":
        data = track(p, results["conform"]["clock"])
        require(
            all(
                (v["name"].casefold(), v["tag"])
                != (data["name"].casefold(), data["tag"])
                for k, v in tracks.items()
                if k != key
            ),
            "Use a distinct track name for this language.",
        )
        require(tracks.get(key) != data, "No caption changes to save.")
        tracks[key] = data
        require(
            len(encode(tracks).encode()) <= 8 * 1024 * 1024,
            "These captions exceed 8 MiB. Keep additional versions as separate files.",
        )
        decisions.pop(key, None)
        receipt.update(basis=identity(ep, key), count=len(data["events"]))
    elif action == "approveCaptions":
        require(not approved(ep, key), "This track is already approved.")
        require(
            p.get("basis") == identity(ep, key),
            "Review the current track before approval.",
        )
        require(not warnings(tracks[key]), "Resolve overlaps and line warnings first.")
        from studio_access import CURRENT

        operator = CURRENT.get()
        reviewer = operator["id"] if operator else text(p.get("reviewer"), 72)
        decisions[key] = dict(reviewer=reviewer, basis=identity(ep, key))
        receipt.update(decisions[key])
    elif action == "withdrawCaptions":
        require(key in decisions, "This track has no approval.")
        del decisions[key]
    else:
        require(key not in decisions, "Withdraw the track approval before removal.")
        del tracks[key]
    if not decisions:
        ep["signatures"].pop("captions")
    if not tracks:
        ep["draft"].pop("captions")
    st.invalidate(ep, "master")
    st.update(ep, action, receipt)


def stamp(time):
    seconds, ms = divmod(time, 1000)
    minutes, sec = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02}:{minute:02}:{sec:02}.{ms:03}"


def export(ep, key, draft):
    data = current(ep, key)
    require(
        draft is True or approved(ep, key),
        "Review and approve the current track before export.",
    )
    lines = ["WEBVTT", ""]
    for row in data["events"]:
        placement = "10%" if row["position"] == "top" else "85%"
        lines.extend(
            [
                f"{stamp(row['start'])} --> {stamp(row['end'])} line:{placement}",
                html.escape(row["line"], quote=False),
                "",
            ]
        )
    return dict(
        content="\n".join(lines) + "\n",
        tag=data["tag"],
        basis=identity(ep, key),
        warnings=warnings(data),
        approved=approved(ep, key),
    )
