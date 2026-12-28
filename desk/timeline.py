"""Keep reviewed recordings on a fixed picture and effects clock during editorial moves."""

from . import casting
from .core import fingerprint, mix_samples, number, one, require


def stage(ep, choices):
    """Keep proposed placements separate from approved dialogue."""
    d = ep["draft"]
    d["pendingTiming"] = dict(
        basis=continuity(ep),
        selected=choices,
    )


def continuity(ep):
    d = ep["draft"]
    return fingerprint(
        {
            "cast": d["cast"],
            "cues": d["cues"],
            "mode": d["mode"],
            "picture": ep["versions"].get("render"),
            "reference": ep["versions"].get("conform"),
        }
    )


def placement(take, row, start, limit):
    length = take["samples"]
    require(
        0 <= start and start + length <= limit,
        "Keep the full take inside the program clock.",
    )
    offset = start - row["in"] * 48
    require(abs(offset) <= 120000 * 48, "Keep take offsets within two minutes.")
    whole, remainder = divmod(abs(offset), 48)
    sign = -1 if offset < 0 else 1
    updated = dict(
        take,
        offset=whole * sign,
        start=start,
        fitMs=casting.fit_ms(start, length, row["out"]),
    )
    updated.pop("offsetExtra", None)
    if remainder:
        updated["offsetExtra"] = sign * remainder
    return updated


def apply(st, ep, p):
    """The client identifies cues and endpoints. It never supplies a recording or permission."""
    casting.work_ready(ep)
    d = ep["draft"]
    require(d["selected"] and not d.get("pendingTiming"), "Review the current take selections first.")
    track = one(p.get("track"), ("linked", "captions", "takes"))
    slip = number(p.get("slip", 0), -5760000, 5760000)
    require(not slip or track != "captions", "Dialogue is locked.")
    moves = p.get("moves")
    require(type(moves) is list and 0 < len(moves) <= len(d["cues"]), "Check selected cues.")
    clock = st.results(ep)["conform"]["clock"]
    end = mix_samples(clock)
    rows = list(d["cues"])
    choices = d["selected"].copy()
    previous = -1
    for edit in moves:
        require(type(edit) is dict, "Choose a timing preview.")
        index = number(edit.get("index"), previous + 1, len(rows) - 1)
        previous = index
        old = rows[index]
        a = number(edit.get("in"), clock["lead"], clock["end"] - 1)
        b = number(edit.get("out"), a + 1, clock["end"])
        rows[index] = row = old | {"in": a, "out": b}
        require(track != "takes" or row == old, "Subtitles are locked.")
        uid = row["id"]
        if uid in choices:
            take = choices[uid]
            shift = (a - old["in"]) * 48 if track == "linked" else 0
            choices[uid] = placement(take, row, take["start"] + shift + slip, end)
    require(
        all(a["out"] <= b["in"] for a, b in zip(rows, rows[1:], strict=False)),
        "This edit overlaps adjacent subtitles.",
    )
    timing = rows != d["cues"]
    require(timing or choices != d["selected"], "No timing changes to apply.")
    casting.spec_inputs(st, ep, "mix")
    if timing:
        require(
            not any(casting.pickup_requested(d, uid, parent)
                    for uid, take in choices.items() for parent in take.get("parents", [])),
            "Resolve pickup holds on the source recordings or replace the combined take before retiming.",
        )
        d["cues"] = rows
        if d.get("imported") and d["originDraft"] == d["imported"]:
            d["originDraft"] = "edited-" + d["imported"]
        st.invalidate(ep, "translation")
        stage(ep, choices)
    else:
        d["selected"] = choices
        st.invalidate(ep, "mix")
    st.update(ep, "timeline edit", dict(track=track, count=len(moves), slip=slip, review=timing))


def resolve(st, ep, p):
    d = ep["draft"]
    pending = d.get("pendingTiming")
    require(pending, "No dialogue positions are pending.")
    if p.get("discard") is True:
        del d["pendingTiming"]
        st.update(ep, "discard timing", {})
        return
    casting.work_ready(ep)
    require(not d["selected"], "Keep or clear the newer take selections before applying earlier ones.")
    require(pending["basis"] == continuity(ep), "The cast or edition changed. Recheck takes manually.")
    choices = {}
    for row in casting.spoken(d):
        old = pending["selected"].get(row["id"])
        if old:
            choices[row["id"]] = dict(
                old,
                recordingBasis=old.get("recordingBasis", old["basis"]),
                basis=casting.line_basis(ep, row),
            )
    require(choices and len(choices) == len(pending["selected"]), "Check the selected dialogue lines.")
    d["selected"] = choices
    casting.spec_inputs(st, ep, "mix")
    del d["pendingTiming"]
    st.invalidate(ep, "mix")
    st.update(ep, "review timing", dict(count=len(choices)))


def same_recordings(before, after):
    """Undo may move the same files. Never resurrect a replaced or cleared selection."""
    if before.keys() != after.keys():
        return False
    immutable = ("job", "cue", "sha", "file", "performer", "scope", "source")
    return all(
        all(a.get(k) == after[uid].get(k) for k in immutable)
        and a.get("recordingBasis", a["basis"]) == after[uid].get("recordingBasis", after[uid]["basis"])
        for uid, a in before.items()
    )
