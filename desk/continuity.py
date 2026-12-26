"""Match a review catalog to an exact, unchanged SRT before copying speaker notes."""

from __future__ import annotations

from collections import Counter

from .core import fingerprint, require, require_file, safe, text
from .language import cue, parse_srt


# A style describes the earlier review edition. It is never a voice license or
# evidence that a performer, production mix, timing or translation was approved.
KINDS = {
    "Dialogue": "dialogue",
    "Thought": "dialogue",
    "High": "dialogue",
    "HighThought": "dialogue",
    "Narration": "narration",
    "HighNarration": "narration",
    "Lyrics": "song",
    "Credit": "sign",
    "Sign": "sign",
    "Title": "sign",
    "Credits": "sign",
}
FIELDS = {"id", "in", "out", "en", "zh", "who", "role", "style", "chapter"}
ITEM = {
    "library",
    "key",
    "title",
    "fps",
    "duration",
    "pts",
    "start",
    "stop",
    "aspect",
    "rows",
}


def ready(st, ep, results):
    d = ep["draft"]
    require(
        "conform" in results
        and "conform" in ep["versions"]
        and d.get("imported")
        and d["imported"] == d["originDraft"]
        and d["cues"]
        and not ep["signatures"].get("language"),
        "Use an unedited SRT draft before adding speaker notes. Preserve existing work in History.",
    )
    a = st.data("assets", d["imported"])
    require(
        a["role"] == "english" and a["episode"] == ep["id"],
        "Check the original SRT for this episode.",
    )
    src = safe(st.root, "assets", a["file"], file=True)
    require_file(src, a["sha"])
    clock = results["conform"]["clock"]
    original = parse_srt(src, clock)
    require(
        len(original) == len(d["cues"])
        and all(
            current == base | {"id": current["id"]}
            for current, base in zip(d["cues"], original, strict=True)
        ),
        "This draft has edits. Keep your changes or return to a copy of the unedited import.",
    )
    return a, clock


def match_clock(item, c):
    counts = ("start", "stop", "pts", "duration")
    require(
        all(type(item[k]) is int for k in counts)
        and item["start"] >= 0
        and item["stop"] - item["start"] == c["frames"]
        and item["pts"] == c["lead"]
        and item["duration"] == c["end"]
        and all(
            isinstance(item[k], list)
            and all(type(x) is int for x in item[k])
            and item[k] == c[k]
            for k in ("fps", "aspect")
        ),
        "The catalog clock or picture shape differs. Check the cut, frame rate and lead.",
    )


def convert(src, current, i):
    require(
        isinstance(src, dict) and set(src) == FIELDS,
        f"Check fields on catalog line {i}.",
    )
    require(
        type(src["in"]) is int
        and type(src["out"]) is int
        and all(src[k] == current[k] for k in ("in", "out", "en")),
        f"The wording or timing differs at line {i}. Keep the two drafts separate.",
    )
    text(src["id"], 140)
    role = text(src["role"], 72)
    style = text(src["style"], 50)
    chapter = text(src["chapter"], 125, blank=True)
    require(style in KINDS, f"Unknown review style at line {i}. Check its role first.")
    # In the pilot catalog 'End' marks the closing vocal. An ordinary credit
    # is on-screen lettering. Neither belongs in spoken dialogue.
    kind = "song" if style == "Credits" and role == "End" else KINDS[style]
    require(
        isinstance(src["zh"], str) and src["zh"].strip(),
        f"No source wording at line {i}. Keep the drafts separate.",
    )
    source = text(src["zh"], 800, lines=True)
    speaker = text(src["who"], 72)
    hints = []
    if "Thought" in style:
        hints.append("Inner thought.")
    if style.startswith("High"):
        hints.append("Check placement over lettering.")
    if chapter:
        hints.append("Section · " + chapter)
    return cue(
        {
            **current,
            "source": source,
            "speaker": speaker,
            "kind": kind,
            "direction": " ".join(hints),
        },
        current["in"],
        current["out"],
        current["id"],
    )


def preview(st, ep, results, item):
    require(
        isinstance(item, dict) and set(item) == ITEM and isinstance(item["rows"], list),
        "Choose one matching review catalog item.",
    )
    asset, c = ready(st, ep, results)
    match_clock(item, c)
    d = ep["draft"]
    require(
        len(item["rows"]) == len(d["cues"]), "The number of lines differs from the SRT."
    )
    values = [
        convert(s, r, i)
        for i, (s, r) in enumerate(zip(item["rows"], d["cues"], strict=True), 1)
    ]
    require(
        len({s["id"] for s in item["rows"]}) == len(values),
        "Duplicate line in the review catalog.",
    )
    receipt = dict(
        library=text(item["library"], 140),
        cut=text(item["key"], 140),
        title=text(item["title"], 200),
        reference=ep["versions"]["conform"],
        subtitle=asset["sha"],
        catalogItem=fingerprint(item),
        cues=fingerprint(values),
        counts=dict(Counter(r["kind"] for r in values)),
    )
    receipt["ticket"] = fingerprint([ep["id"], ep["rev"], receipt])
    return values, receipt


def apply(st, ep, results, p):
    rows, receipt = preview(st, ep, results, p.get("item"))
    require(
        p.get("checked") is True and p.get("ticket") == receipt["ticket"],
        "Check the episode and performance against this preview before adding notes.",
    )
    d = ep["draft"]
    d.update(cues=rows, originDraft="review-" + receipt["ticket"])
    st.invalidate(ep, "translation")
    st.update(ep, "review speaker notes", receipt)
