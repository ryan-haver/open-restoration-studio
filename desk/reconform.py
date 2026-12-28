"""Copy reviewed subtitle intervals between separately prepared editions."""

from bisect import bisect_right
from fractions import Fraction

from .core import fingerprint, ident, number, require


def boundary(clock, frame):
    if frame == clock["frames"]:
        return clock["end"]
    num, den = clock["fps"]
    return clock["lead"] + (2 * frame * 1000 * den + num) // (2 * num)


def segments(source, target, mapping):
    require(
        Fraction(*source["fps"]) == Fraction(*target["fps"]),
        "Use two references at the same frame rate. Retiming needs a separate review.",
    )
    require(
        type(mapping) is list and 1 <= len(mapping) <= 6000,
        "Enter between one and 6,000 matching ranges.",
    )
    spans = []
    for entry in mapping:
        require(
            type(entry) is list and len(entry) == 3,
            "Use old start, old end and new start.",
        )
        first = number(entry[0], 0, source["frames"] - 1)
        end = number(entry[1], first + 1, source["frames"])
        new = number(entry[2], 0, target["frames"] - (end - first))
        spans.append((first, end, new))
    spans.sort()
    destinations = sorted((n, n + b - a) for a, b, n in spans)
    for rows in [spans, destinations]:
        require(
            all(a[1] <= b[0] for a, b in zip(rows, rows[1:], strict=False)),
            "Overlapping ranges are ambiguous. Map each occurrence separately.",
        )
    continuous = []
    for first, end, new in spans:
        if continuous:
            start, previous_end, mapped = continuous[-1]
            if first == previous_end and first - start == new - mapped:
                continuous[-1] = (start, end, mapped)
                continue
        continuous.append((first, end, new))
    return continuous


def remap(source, target, mapping, cues):
    spans = segments(source, target, mapping)
    starts = [boundary(source, a) for a, _, _ in spans]
    moved, skipped = [], []
    previous = source["lead"]
    for i, cue in enumerate(cues, 1):
        start, stop = cue["in"], cue["out"]
        require(
            previous <= start < stop <= source["end"],
            "Check the original subtitle order.",
        )
        previous = stop
        index = bisect_right(starts, start) - 1
        if index < 0 or start >= boundary(source, spans[index][1]):
            skipped.append([i, "No matching range"])
            continue
        a, b, n = spans[index]
        old_end = boundary(source, b)
        if stop > old_end:
            skipped.append([i, "Crosses an edit"])
            continue

        # Snap exact picture boundaries on the new rational clock. Preserve
        # sub-frame offsets for dialogue spotted between frame boundaries.
        def shift(ms, a=a, b=b, n=n):
            num, den = source["fps"]
            closest = round(Fraction((ms - source["lead"]) * num, den * 1000))
            frame = max(a, min(closest, b))
            if boundary(source, frame) > ms:
                frame -= 1
            return boundary(target, n + frame - a) + ms - boundary(source, frame)

        left, right = shift(start), shift(stop)
        if not boundary(target, n) <= left < right <= boundary(target, n + b - a):
            skipped.append([i, "Check fractional timing"])
            continue
        row = dict(cue, uncertain=True)
        row.pop("id", None)
        row.update({"in": left, "out": right})
        moved.append((i, row))
    moved.sort(key=lambda item: item[1]["in"])
    require(
        all(a[1]["out"] <= b[1]["in"] for a, b in zip(moved, moved[1:], strict=False)),
        "Rounding would overlap two subtitles. Adjust the map or spot these lines manually.",
    )
    return moved, skipped


def preview(st, ep, p):
    source = st.get(ident(p.get("source")))
    require(
        source["id"] != ep["id"] and source["project"] == ep["project"],
        "Choose a different edition in this project.",
    )
    require(
        not ep["draft"]["cues"],
        "Prepare a separate edition with an empty subtitle track.",
    )
    require(source["draft"]["cues"], "The earlier edition needs saved subtitles.")
    for item in (source, ep):
        require("conform" in item["versions"], "Prepare both program references first.")
        require(
            not st.sql(
                "SELECT 1 FROM jobs WHERE episode=? AND state IN ('queued','running','stopping')",
                item["id"],
            ).fetchone(),
            "Wait for jobs on both editions to finish.",
        )
    old = st.results(source)["conform"]["clock"]
    new = st.results(ep)["conform"]["clock"]
    mapping = p.get("mapping")
    if mapping is None:
        require(
            old["frames"] == new["frames"],
            "Lengths differ. Specify the matching frames.",
        )
        mapping = [[0, old["frames"], 0]]
    cues = source["draft"]["cues"]
    moved, skipped = remap(old, new, mapping, cues)
    basis = dict(
        source=source["id"],
        revision=source["rev"],
        destination=ep["id"],
        targetRevision=ep["rev"],
        old=source["versions"]["conform"],
        new=ep["versions"]["conform"],
        mapping=mapping,
    )
    ticket = fingerprint([basis, moved, skipped])
    return dict(
        ticket=ticket,
        basis=basis,
        skipped=skipped,
        moved=moved,
        originalTimes=[[r["in"], r["out"]] for r in cues],
    )


def apply(st, ep, p):
    from .store import validate_cues

    result = preview(st, ep, p)
    require(
        p.get("ticket") == result["ticket"] and p.get("checked") is True,
        "The map or source changed. Compare the latest editions before saving.",
    )
    require(
        result["moved"] and (not result["skipped"] or p.get("omit") is True),
        "Confirm every omitted subtitle before applying the map.",
    )
    clock = st.results(ep)["conform"]["clock"]
    rows = validate_cues(
        [row for _, row in result["moved"]], clock["end"], clock["lead"]
    )
    st.invalidate(ep, "translation")
    ep["draft"].update(
        cues=rows,
        imported=None,
        originDraft="mapped-" + result["ticket"],
        languageOK=False,
    )
    st.update(
        ep,
        "subtitle reconform",
        dict(
            result["basis"],
            ticket=result["ticket"],
            count=len(rows),
            omitted=[n for n, _ in result["skipped"]],
        ),
    )
