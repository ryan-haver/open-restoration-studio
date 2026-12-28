"""Edition-bound shot decisions. A sample and its render have separate evidence."""

from bisect import bisect_right
from itertools import pairwise

from .core import fingerprint, now, number, one, require, text


def stage_of(kind):
    return "sample" if kind == "sample" else "picture"


def ranked(warnings):
    """Stable review order. Older editions have no trigger values on file."""
    def priority(index):
        warning = warnings[index]
        blocking = warning.get("kind") in ("new black frame", "possible freeze")
        threshold = warning.get("threshold")
        multiple = warning.get("score", 0) / threshold if threshold else 0
        return (not blocking, -multiple, warning["frame"], index)

    return sorted(range(len(warnings)), key=priority)


def plan(ep, results):
    """Intersect the actual reviewed time span with editorial or proposed cuts."""
    kind = "render" if "render" in results else "sample"
    if kind not in results:
        return None
    ref = results["conform"]
    artifact = results[kind]
    first, stop = artifact["range"]
    count = ref["clock"]["frames"]
    require(
        0 <= first < stop <= count
        and stop - first == artifact["clock"]["frames"]
        and (kind != "render" or (first == 0 and stop == count)),
        "The comparison no longer matches the source frame range.",
    )
    job = ep["versions"][kind]
    ranges = ep["draft"]["ranges"]
    if ranges:
        spans = [(z["first"], z["end"]) for z in ranges]
        basis = "edited"
    else:
        cuts = ref.get("suggested", [])
        boundaries = [0, *cuts, count]
        spans = list(pairwise(boundaries))
        basis = "suggested" if cuts else "continuous"
    rows = []
    prev = 0
    for index, (a, b) in enumerate(spans, 1):
        require(a == prev and a < b <= count, "Check shot boundaries and coverage.")
        prev = b
        if a < stop and b > first:
            rows.append(
                dict(shot=index, first=max(first, a), end=min(stop, b), flags=[])
            )
    require(prev == count and rows, "A shot is missing from this comparison.")
    starts = [row["first"] for row in rows]
    for n, alarm in enumerate(artifact["warnings"]):
        frame = number(alarm["frame"], first, stop - 1)
        # A render may use multiple 1,200-frame parts per editorial shot.
        # Assign by absolute frame, never by chunk ID or by screen position.
        rows[bisect_right(starts, frame) - 1]["flags"].append(n)
    return dict(
        job=job,
        kind=kind,
        stage=stage_of(kind),
        source=ep["versions"]["conform"],
        basis=basis,
        truncated=not ranges and bool(ref.get("truncated")),
        rows=rows,
        ranked=ranked(artifact['warnings']),
    )


def required_frames(row, result):
    return {result["warnings"][i]["frame"] for i in row["flags"]}


def evidence(ep, kind):
    return ep.get("inspections", {}).get(kind, {})


def decision(ep, results, p):
    review = plan(ep, results)
    require(
        review and p.get("job") == review["job"],
        "Reload the current comparison before checking this shot.",
    )
    kind = review["kind"]
    require(
        review["stage"] not in ep["signatures"],
        "Reopen this approval before changing the shot checks.",
    )
    shot = number(p.get("shot"), 1, 2000)
    row = next((r for r in review["rows"] if r["shot"] == shot), None)
    require(row, "This shot is outside the comparison.")
    frame = number(p.get("frame"), row["first"], row["end"] - 1)
    verdict = one(p.get("verdict"), ("checked", "repair"))
    old = evidence(ep, kind).get(str(shot))
    markers = required_frames(row, results[kind])
    seen = p.get("seen", [])
    require(
        type(seen) is list
        and len(seen) <= len(markers)
        and all(type(f) is int and f in markers for f in seen)
        and len(seen) == len(set(seen)),
        "Check the highlighted frames in this shot.",
    )
    if verdict == "checked":
        require(
            p.get("checked") is True and set(seen) == markers,
            "Inspect all highlighted frames and confirm the shot in motion.",
        )
    reason_needed = bool(
        markers or verdict == "repair" or (old and old["verdict"] == "repair")
    )
    note = text(p.get("note", ""), 400, blank=True, lines=True)
    require(
        note or not reason_needed,
        "Record what changed or why the flagged detail is acceptable.",
    )
    saved = dict(
        job=review["job"],
        source=review["source"],
        shot=shot,
        first=row["first"],
        end=row["end"],
        frame=frame,
        verdict=verdict,
        name=text(p.get("name"), 64),
        seen=sorted(seen),
        note=note,
        when=now(),
    )
    ep.setdefault("inspections", {}).setdefault(kind, {})[str(shot)] = saved
    return saved


def seal(ep, results, kind):
    review = plan(ep, results)
    require(review and review["kind"] == kind, "Review the current edition first.")
    require(
        not review["truncated"],
        "Cut detection stopped early. Save corrected shots or use shorter sections.",
    )
    checks = evidence(ep, kind)
    require(
        len(checks) == len(review["rows"]),
        "Finish checking every shot before approval.",
    )
    for row in review["rows"]:
        item = checks.get(str(row["shot"]))
        markers = required_frames(row, results[kind])
        require(
            item
            and item["job"] == review["job"]
            and item["source"] == review["source"]
            and item["shot"] == row["shot"]
            and item["first"] == row["first"]
            and item["end"] == row["end"]
            and row["first"] <= item["frame"] < row["end"]
            and item["verdict"] == "checked"
            and set(item["seen"]) == markers
            and (not markers or item["note"]),
            "Recheck any missing, changed or unresolved shots before approval.",
        )
    return dict(
        digest=fingerprint(checks),
        count=len(checks),
        basis=review["basis"],
        truncated=review["truncated"],
        flags=fingerprint(results[kind]["warnings"]),
    )


def summary(ep):
    kind = "render" if "render" in ep["versions"] else "sample"
    rows = evidence(ep, kind).values()
    if not rows:
        return None
    return dict(
        checked=sum(row["verdict"] == "checked" for row in rows),
        repair=sum(row["verdict"] == "repair" for row in rows),
    )
