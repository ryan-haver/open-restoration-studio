"""File-clock subtitle drafts, localized proposals and evidence-backed English review."""

from __future__ import annotations
from fractions import Fraction as F
from pathlib import Path
import re
import subprocess
from .core import (
    APP,
    Problem,
    fingerprint,
    now,
    one,
    read,
    record,
    require,
    space,
    text,
)
from .media import comparison, ff, result_file, srt, stamp
from .local_models import LANGUAGES, checked, choose
from .providers import GPU_MIN_MIB, device, environment, vram

TYPES = ("dialogue", "sign", "song", "narration")


def defaults():
    return dict(
        cues=[],
        languageOK=False,
        glossary="",
        asrLanguage=None,
        adapterIds={},
        imported=None,
        originDraft="manual",
    )


def clean(value, limit=500, blank=False):
    s = text(value, limit, blank=blank, lines=True)
    require(
        (not s or all(z.strip() for z in s.split("\n")))
        and not re.search(r"<[^>]+>|[{}]|\\[Nnh]|\u2028|\u2029", s),
        "Use plain subtitle text without formatting tags or empty lines inside a cue.",
    )
    return s


def cue(row, a, b, uid):
    spoken = text(row.get("source", ""), 800, blank=True, lines=True)
    en = clean(row.get("en", ""), blank=True)
    require(en or spoken, "Add source or English text before saving the cue.")
    return {
        "id": uid,
        "in": a,
        "out": b,
        "en": en,
        "source": spoken,
        "meaning": text(row.get("meaning", ""), 500, blank=True, lines=True),
        "speaker": text(row.get("speaker", ""), 72, blank=True),
        "kind": one(row.get("kind", "dialogue"), TYPES),
        "direction": text(row.get("direction", ""), 500, blank=True, lines=True),
        "dub": clean(row.get("dub", ""), blank=True),
        "uncertain": row.get("uncertain") is True,
    }


def checks(rows, c):
    report = []
    ms = F(1000, 1) / F(*c["fps"])
    prior = None
    for n, r in enumerate(rows):
        duration = r["out"] - r["in"]
        en = r["en"]
        lines = en.splitlines()
        flags = []
        if not en:
            flags.append("Needs English")
        if r["uncertain"]:
            flags.append("Wording unresolved")
        if duration < ms:
            flags.append("Shorter than a frame")
        if duration < 833 or duration > 7000:
            flags.append("Check duration")
        if len(lines) > 2 or any(len(x) > 42 for x in lines):
            flags.append("Check line breaks")
        if len(en.replace("\n", "")) * 1000 > 20 * duration:
            flags.append("Over 20 characters per second")
        elif len(en.replace("\n", "")) * 1000 > 17 * duration:
            flags.append("Over the 17 characters per second target")
        if prior and r["in"] - prior["out"] < ms * 2:
            flags.append("Under two frames between cues")
        if r["kind"] == "sign":
            flags.append("Check sign placement")
        if not r["speaker"] and r["kind"] in ("dialogue", "narration"):
            flags.append("Assign before dubbing")
        if flags:
            report.append(dict(i=n, id=r["id"], warnings=flags))
        prior = r
    return report


def timing(row, c):
    require(
        row["out"] - row["in"] >= F(1000, 1) / F(*c["fps"]),
        "A cue is shorter than a picture. Adjust its timing.",
    )
    require(
        row["en"] and not row["uncertain"],
        "Finish missing or uncertain English before approving this edition.",
    )


def parse_srt(path, clock):
    from .store import validate_cues

    data = path.read_text(encoding="utf-8-sig").strip()
    pattern = re.compile(r"(\d{2}):([0-5]\d):([0-5]\d)[,.](\d{3})")

    def at(value):
        m = pattern.fullmatch(value.strip())
        require(m, "Use a plain UTF-8 SRT with millisecond timestamps.")
        h, m, s, v = map(int, m.groups())
        return ((h * 60 + m) * 60 + s) * 1000 + v

    result = []
    blocks = re.split(r"\n(?:[ \t]*\n)+", data)
    offset = 0
    for i, raw in enumerate(blocks, 1):
        block_start = data.index(raw, offset)
        offset = block_start + len(raw)
        lines = raw.split("\n")
        numbered = lines[0].strip().isdecimal()
        if numbered:
            lines.pop(0)
        require(
            len(lines) >= 2 and lines[0].count("-->") == 1,
            f"Check the time range of subtitle {i}.",
        )
        a, b = map(at, lines[0].split("-->"))
        for index, line in enumerate(lines[1:], 1):
            if re.match(r"^\s*\d+:\d+:\d+.*?-->", line):
                n = data.count("\n", 0, block_start) + int(numbered) + index + 1
                raise Problem(f"Missing blank line before the subtitle at line {n}.")
        result.append({"in": a, "out": b, "en": "\n".join(lines[1:])})
    return validate_cues(result, clock["end"], clock["lead"])


def signed_basis(ep):
    d = ep["draft"]
    return fingerprint(
        dict(
            source=d["source"],
            reference=ep["versions"].get("conform"),
            picture=ep["versions"].get("render"),
            language=ep["language"],
            edition=ep["versions"].get("language"),
            rows=d["cues"],
            terms=d["glossary"],
            origin=d["originDraft"],
        )
    )


def approved(ep):
    return (
        ep["signatures"].get("language", {}).get("digest") == signed_basis(ep)
        and "language" in ep["versions"]
    )


def sign(ep, results, p):
    from .treatments import signed

    result = results.get("language")
    require(
        signed(ep, "picture")
        and result
        and result["rowsDigest"] == fingerprint(ep["draft"]["cues"])
        and p.get("job") == ep["versions"]["language"],
        "Prepare this exact picture and English review first.",
    )
    require(
        p.get("checked") is True,
        "Confirm bilingual review against the selected performance.",
    )
    for row in ep["draft"]["cues"]:
        timing(row, results["conform"]["clock"])
    sig = dict(
        name=text(p.get("name"), 64),
        when=now(),
        digest=signed_basis(ep),
        job=p["job"],
        note=text(p.get("note", ""), 500, blank=not result["checks"]),
    )
    ep["signatures"]["language"] = sig
    ep["draft"]["languageOK"] = True
    return sig


def first_picture(t, clock):
    """First picture whose millisecond timestamp is at or beyond an edge."""
    num, den = clock["fps"]
    # Integer cross product for round-half-up display timestamps.
    delta = 2 * (t - clock["lead"]) - 1
    index = -((-delta * num) // (2000 * den))
    return min(clock["frames"], max(0, index))


def ass_edge(t, clock):
    lo = t // 10 * 10
    nearest = ((t + 5) // 10) * 10
    if clock and first_picture(t, clock) != first_picture(nearest, clock):
        return lo if nearest > t else lo + 10
    return nearest


def aligned_ass(rows, clock):
    return all(
        ass_edge(row["in"], clock) < ass_edge(row["out"], clock)
        and all(
            first_picture(t, clock) == first_picture(ass_edge(t, clock), clock)
            for t in (row["in"], row["out"])
        )
        for row in rows
    )


def output_ass(rows, aspect, clock=None):
    width = round(F(*aspect) * 1080)
    header = f"""[Script Info]
Title: English
ScriptType: v4.00+
PlayResX: {width}
PlayResY: 1080
ScaledBorderAndShadow: yes
WrapStyle: 0
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Dialogue,Arial,54,&H00FFFFFF,&H00FFFFFF,&H00101214,&H80000000,-1,0,0,0,100,100,0,0,1,2.7,0,2,55,55,62,1
Style: Sign,Arial,48,&H00FFFFFF,&H00FFFFFF,&H00101214,&H80000000,-1,0,0,0,100,100,0,0,1,2.7,0,8,55,55,62,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def asstime(t):
        value = stamp(ass_edge(t, clock), ".")[:-1]
        hour, tail = value.split(":", 1)
        return f"{int(hour)}:{tail}"

    entries = []
    for row in rows:
        a, b = asstime(row["in"]), asstime(row["out"])
        require(a != b, "A cue is too short for ASS. Extend it first.")
        style = "Sign" if row["kind"] == "sign" else "Dialogue"
        wording = row["en"].replace("\n", r"\N")
        entries.append(f"Dialogue: 0,{a},{b},{style},,0,0,0,,{wording}")
    return header + "\n".join(entries) + "\n"


def prepare(spec, out, report):
    d = spec["episode"]["draft"]
    rows = d["cues"]
    c = spec["results"]["conform"]["clock"]
    require(rows and all(r["en"] for r in rows), "Supply English for every cue first.")
    report("Checking reading speed and timing", 8)
    flags = checks(rows, c)
    sub = out / "english.srt"
    sub.write_text(srt(rows), encoding="utf8", newline="\n")
    unsupported = [i for i, row in enumerate(rows, 1) if not aligned_ass([row], c)]
    styled = not unsupported
    if styled:
        (out / "english.ass").write_text(
            output_ass(rows, c["aspect"], c), encoding="utf8", newline="\n"
        )
    actual = parse_srt(sub, c)
    require(
        [(r["in"], r["out"], r["en"]) for r in actual]
        == [(r["in"], r["out"], r["en"]) for r in rows],
        "The English file changed on readback.",
    )
    space(out, max(192 * 1048576, c["frames"] * 50000))
    report("Building the timed viewer", 27)
    ref = result_file(spec, "conform", "reference.mkv")
    picture = result_file(spec, "render", "picture.mkv")
    comparison(spec, out, ref, picture, report, subs=sub)
    record(
        out / "checks.json",
        dict(
            cues=len(rows),
            checks=flags,
            unsupportedASSCues=unsupported,
            precision=dict(srt="1 ms", ass="10 ms, frame-aware" if styled else "unrepresentable"),
            language=spec["episode"]["language"],
        ),
    )
    return dict(
        checks=flags,
        count=len(rows),
        assAvailable=styled,
        firstUnsupportedASS=unsupported[0] if unsupported else None,
        rowsDigest=fingerprint(rows),
        termsDigest=fingerprint(d["glossary"]),
    )


def listen(spec, out, report):
    from .store import validate_cues

    d = spec["episode"]["draft"]
    cfg = checked(spec, "whisper")
    c = spec["results"]["conform"]["clock"]
    path = result_file(spec, "conform", "reference.mkv")
    language = one(d["asrLanguage"], LANGUAGES)
    scratch = out.parent
    request = scratch / "performance.wav"
    proof = out / "recognition.json"
    report("Preparing a speech copy", 8)
    space(out, c["end"] * 32 + 64 * 1048576)
    ff(
        "-i",
        path,
        "-map",
        "0:a:0",
        "-ac",
        1,
        "-ar",
        16000,
        "-c:a",
        "pcm_s16le",
        request,
    )
    report("Transcribing the selected language locally")
    with device([cfg]):
        free = vram(GPU_MIN_MIB["whisper"])
        command = [
            cfg["executable"],
            "-I",
            "-B",
            APP / "desk/listen_local.py",
            Path(cfg["files"]["weight"]["path"]).parent,
            request,
            language,
            proof,
        ]
        try:
            subprocess.run(
                command,
                env=environment(),
                stdin=subprocess.DEVNULL,
                check=True,
                timeout=14400,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise Problem(
                "Local speech recognition failed. Check GPU memory and the language selection."
            ) from exc
    raw = read(proof)
    offset = round(F(*c["audioStart"]) * 1000)
    rows = []
    previous = c["lead"]
    review = []
    for row in raw["segments"]:
        a = max(previous, offset + row["start"])
        b = min(c["end"], offset + row["stop"])
        if a >= b:
            review.append(
                [
                    row["start"] + offset,
                    row["stop"] + offset,
                    "overlapping recognition omitted",
                ]
            )
            continue
        if row["boundary"] or a != offset + row["start"]:
            review.append([a, b, "review window boundary"])
        try:
            wording = text(row["source"], 800, lines=True)
        except Problem:
            review.append([a, b, "Unusable recognition. Listen and type this range."])
            continue
        rows.append({"in": a, "out": b, "source": wording, "uncertain": True})
        previous = b
    review += [[a + offset, b + offset, m] for a, b, m in raw["review"]]
    require(
        rows,
        "No speech recognized. Listen to the selected track and check the language.",
    )
    return dict(
        language=language,
        rows=validate_cues(rows, c["end"], c["lead"]),
        review=review,
        provider=cfg["identity"],
        freeMiB=free,
    )


def proposals(rows, translated):
    changed = []
    review = []
    for row, wording in zip(rows, translated, strict=True):
        try:
            proposal = clean(wording)
        except Problem:
            proposal = row["en"]
            review.append(
                [
                    row["in"],
                    row["out"],
                    "Unusable suggestion. Existing wording kept for review.",
                ]
            )
        changed.append(row | {"en": proposal, "uncertain": True})
    return changed, review


def translate(spec, out, report):
    from .translate_local import batches, batch

    cfg = checked(spec, "qwen")
    ep = spec["episode"]
    d = ep["draft"]
    rows = d["cues"]
    glossary = d["glossary"]
    require(
        rows and all(r["source"] for r in rows),
        "Give every cue source text before requesting a translation.",
    )
    groups = list(batches(rows))
    translated = []
    with device([cfg]):
        free = vram(GPU_MIN_MIB["qwen"])
        for i, part in enumerate(groups):
            report(
                f"Translating group {i + 1} of {len(groups)}", 12 + 80 * i / len(groups)
            )
            translated.extend(
                batch(
                    cfg["executable"],
                    cfg["files"]["weight"]["path"],
                    out.parent,
                    part,
                    glossary,
                    ep["language"],
                    i,
                )
            )
    require(len(rows) == len(translated), "Translation coverage failed.")
    changed, review = proposals(rows, translated)
    record(out / "translations.json", dict(source=fingerprint(rows), rows=changed))
    return dict(
        rows=changed,
        review=review,
        source=fingerprint(rows),
        provider=cfg["identity"],
        freeMiB=free,
    )


def request(st, ep, p):
    d = ep["draft"]
    key = one(p.get("kind"), ("transcript", "translation"))
    require("conform" in ep["versions"], "Prepare the source reference first.")
    require(
        not ep["signatures"].get("language"),
        "Start a new language revision before replacing approved dialogue.",
    )
    if key == "transcript":
        d["asrLanguage"] = one(p.get("language"), LANGUAGES)
        choose(st, d, "whisper")
    else:
        require(
            d["cues"] and all(x["source"] for x in d["cues"]),
            "Provide source text or adopt a transcript first.",
        )
        choose(st, d, "qwen")
    return key


def adopt(st, ep, p, results):
    from .store import validate_cues

    stage = one(p.get("kind"), ("transcript", "translation"))
    require(
        stage in results
        and ep["versions"][stage] == p.get("job")
        and ep["draft"]["mode"] != "manual",
        "Select a current draft.",
    )
    if stage == "translation":
        require(
            results[stage]["source"] == fingerprint(ep["draft"]["cues"]),
            "The source text changed. Translate again.",
        )
    require(
        p.get("checked") is True,
        "Review changes first. The current cues will be replaced.",
    )
    c = results["conform"]["clock"]
    if stage == "transcript":
        ep["draft"]["transcriptUsed"] = ep["versions"][stage]
    ep["draft"].update(
        cues=validate_cues(results[stage]["rows"], c["end"], c["lead"]),
        originDraft=ep["versions"][stage],
        languageOK=False,
    )
    return stage
