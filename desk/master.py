"""Immutable release build. Compare decoded video, audio, and text to the approved edit."""

from __future__ import annotations
import hashlib
import shutil
import subprocess

from . import language, casting, treatments
from .core import MIB, digest, mix_samples, fingerprint, record, require, require_file, space
from .detail import seek
from .media import (
    audio_digest,
    clock,
    compare_clock,
    decoded_hash,
    ff,
    info,
    original,
    probe,
    result_file,
    srt,
)

TAGS = {
    "und": "Unconfirmed",
    "yue": "Cantonese",
    "cmn": "Mandarin",
    "zho": "Chinese",
    "jpn": "Japanese",
    "kor": "Korean",
    "eng": "English",
    "fra": "French",
    "deu": "German",
    "spa": "Spanish",
}
GOALS = {
    "picture": "Restored picture and original sound",
    "english": "English subtitles",
    "dub": "English subtitles and dub",
}


def intent(d):
    # Older local technical workspaces may predate declared delivery intent.
    return d.get("goal") or (
        "dub" if d.get("dub") else "english" if d["cues"] else "picture"
    )


def wants_text(d):
    return intent(d) != "picture"


def wants_mix(d):
    return intent(d) == "dub"


def verify_plan(ep, results=None):
    d = ep["draft"]
    require(
        treatments.signed(ep, "picture"), "Approve the current picture before delivery."
    )
    require(
        intent(d) in GOALS and d.get("audioTag", "und") in TAGS,
        "Confirm delivery settings.",
    )
    if wants_text(d):
        require(
            d["cues"] and language.approved(ep),
            "Complete and approve the current English cues.",
        )
        if results is not None:
            require(
                results["language"]["rowsDigest"] == fingerprint(d["cues"]),
                "English changed after review.",
            )
    if wants_mix(d):
        require(
            d.get("dub") and casting.ready(ep),
            "Approve the full English performance and mix first.",
        )
        if results is not None:
            require(
                results["mix"]["complete"] and not results["mix"]["dialogueOnly"],
                "A preview cannot be shipped as an English mix.",
            )


def signed_inputs(ep):
    return fingerprint({k: v for k, v in ep["signatures"].items() if k != "release"})


def anchors(d, origin):
    n = origin["clock"]["frames"]
    important = {0, n // 2, n - 1}
    cuts = {f for r in d["ranges"] for f in (r["first"], r["end"] - 1)}
    hazards = {r["frame"] for r in origin["warnings"]}
    marks = set()
    if wants_text(d):
        for c in d["cues"]:
            for t in (c["in"], c["out"]):
                frame = language.first_picture(t, origin["clock"])
                marks.update([frame - 1, frame])
    all_frames = sorted(i for i in important | hazards | cuts | marks if 0 <= i < n)
    return (
        set(all_frames),
        sorted(important),
        dict(joins=len(cuts), fineDetail=len(hazards), cueEdges=len(marks)),
    )


def frame_digests(path, total, anchors, report, lo, span):
    """Raw frame checksums in display order. Keep a bounded proof for boundary frames."""
    summary = hashlib.sha256()
    proof = {}
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-xerror",
        "-v",
        "error",
        "-copyts",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-c:v",
        "rawvideo",
        "-threads:v",
        "2",
        "-f",
        "framehash",
        "-hash",
        "sha256",
        "-",
    ]
    count = 0
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
        try:
            for raw in p.stdout:
                if raw.startswith(b"#"):
                    continue
                fields = raw.strip().split(b",")
                require(
                    len(fields) >= 6 and len(fields[5].strip()) == 64,
                    "The frame checksum table is incomplete.",
                )
                val = fields[5].strip()
                summary.update(val)
                if count in anchors:
                    proof[count] = val.decode("ascii")
                count += 1
                if count % max(300, total // 20) == 0:
                    report(
                        "Comparing decoded frames", lo + min(span, span * count / total)
                    )
            require(
                p.wait(timeout=20) == 0
                and count == total
                and len(proof) == len(anchors),
                "Decoded picture coverage changed.",
            )
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
    return summary.hexdigest(), proof


def verify_video(origin, ref, dest, details, d, report):
    c = origin["clock"]
    compare_clock(c, details)
    require(
        details["ptsDigest"] == c["ptsDigest"] and details["timebase"] == c["timebase"],
        "The packaged picture timestamps changed.",
    )
    samples, seeks, kinds = anchors(d, origin)
    report("Reading the approved picture", 39)
    expected, table = frame_digests(ref, c["frames"], samples, report, 39, 15)
    report("Checking all delivered frames", 54)
    value, actual = frame_digests(dest, c["frames"], samples, report, 54, 17)
    require(
        expected == value and actual == table,
        "A decoded frame changed in the master. Keep the earlier version.",
    )
    for n in seeks:
        args, trim = seek(dest, c, n)
        result = ff(
            *args,
            "-an",
            "-map",
            "0:v:0",
            "-vf",
            trim,
            "-frames:v",
            "1",
            "-fps_mode",
            "passthrough",
            "-c:v",
            "rawvideo",
            "-threads:v",
            "2",
            "-f",
            "hash",
            "-hash",
            "sha256",
            "-",
            timeout=120,
        )
        require(
            result.strip().decode() == "SHA256=" + table[n],
            f"Random access failed on frame {n}. Check the edit clock.",
        )
    return dict(
        frames=c["frames"],
        sha256=value,
        anchors=len(samples),
        coverage=kinds,
        boundaryDigest=fingerprint(sorted(table.items())),
        seekFrames=seeks,
        readback="decoded SHA-256 in display order",
    )


def inspect_streams(dest, d, origin):
    rows = probe(["-i", dest], "-show_streams")["streams"]
    dub = wants_mix(d)
    sub = wants_text(d)
    wanted = [
        ("video", None, None, 1),
        ("audio", d.get("audioTag", "und"), "Original", 1),
    ]
    if dub:
        wanted.append(("audio", "eng", "English dub", 0))
    if sub:
        wanted.append(("subtitle", "eng", "English", 0))
    if sub and d.get("styled"):
        wanted.append(("subtitle", "eng", "English (styled)", 0))
    require(len(rows) == len(wanted), "Unexpected number of delivered streams.")
    picked = []
    for index, (row, (kind, tag, title, default)) in enumerate(
        zip(rows, wanted, strict=True)
    ):
        tags = row.get("tags", {})
        require(
            row["codec_type"] == kind
            and row["disposition"]["default"] == default
            and not row["disposition"]["forced"]
            and (not tag or tags.get("language", "und") == tag)
            and (not title or tags.get("title") == title),
            "Track language, order, title or defaults changed.",
        )
        if kind == "subtitle":
            require(
                row["codec_name"]
                == ("ass" if title.endswith("(styled)") else "subrip"),
                "Choose the verified subtitle codec.",
            )
        if title == "English dub":
            require(
                row["codec_name"] == "flac"
                and int(row["sample_rate"]) == 48000
                and row["channels"] == 2
                and int(row.get("bits_per_raw_sample", 0)) == 24,
                "English must be lossless 24-bit stereo at 48 kHz.",
            )
        picked.append(
            dict(
                index=index,
                kind=kind,
                **({"channels": row["channels"]} if kind == "audio" else {}),
                language=tag,
                codec=row["codec_name"],
                title=title,
                default=bool(default),
            )
        )
    require(
        [rows[0]["width"], rows[0]["height"]] == origin["size"],
        "The delivery raster changed.",
    )
    return picked


def verify_english(spec, dest, synced):
    mix = spec["results"]["mix"]
    src = result_file(spec, "mix", "english-mix.wav")
    args = ["-i", dest]
    c = clock(args, info(args, 1), audio=1)
    require(
        c["audioSamples"] == mix["samples"] == mix_samples(synced)
        and c["audioRate"] == 48000
        and c["audioStart"] == [0, 1]
        and abs(c["audioDifferenceMs"]) <= 0.501,
        "English delivery coverage changed. Check the full mix from file zero.",
    )
    pcm = decoded_hash(args, 1)
    require(
        pcm == decoded_hash(["-i", src], 0),
        "Final English differs from the approved stereo mix.",
    )
    return dict(
        pcm24=pcm,
        rate=c["audioRate"],
        samples=c["audioSamples"],
        start=c["audioStart"],
        differenceMs=c["audioDifferenceMs"],
        meter=mix["meter"],
    )


def read_text(dest, stream, fmt):
    return (
        ff(
            "-copyts",
            "-i",
            dest,
            "-map",
            f"0:s:{stream}",
            "-c:s",
            "copy",
            "-f",
            fmt,
            "pipe:1",
        )
        .decode("utf-8-sig")
        .replace("\r", "")
        .strip()
    )


def verify_text(d, dest, out, clock):
    require(
        read_text(dest, 0, "srt") == srt(d["cues"]).strip(),
        "Final English differs from the reviewed cues.",
    )
    styled = language.aligned_ass(d["cues"], clock)
    if styled:
        expected = language.output_ass(d["cues"], clock["aspect"], clock)
        require(
            (out / "english.ass").read_text(encoding="utf8") == expected,
            "Rebuild English review to align the styled subtitle boundaries.",
        )
    else:
        require(
            not d.get("styled") and not (out / "english.ass").exists(),
            "Rebuild English review and deliver SRT only for these timings.",
        )
    if d.get("styled"):
        def content(s):
            return [
                line
                for line in s.splitlines()
                if line.startswith(("Dialogue:", "Style:", "PlayRes"))
            ]

        require(
            content(expected) == content(read_text(dest, 1, "ass")),
            "The selected styled track changed in delivery.",
        )
    return dict(
        count=len(d["cues"]),
        srt=digest(out / "english.srt"),
        ass=digest(out / "english.ass") if styled else None,
        assAvailable=styled,
        styled=bool(d.get("styled")),
        precision="SRT 1 ms. " + ("ASS 10 ms with matching picture boundaries." if styled else "ASS omitted for timing."),
    )


def package(spec, ref, d, out, dest):
    inputs = ["-i", ref]
    maps = ["-map", "0:v:0", "-map", "0:a:0"]
    settings = [
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-c",
        "copy",
        "-disposition:v:0",
        "default",
        "-metadata:s:a:0",
        "title=Original",
        "-metadata:s:a:0",
        "language=" + d.get("audioTag", "und"),
        "-disposition:a:0",
        "default",
    ]
    index = 1
    if wants_mix(d):
        src = result_file(spec, "mix", "english-mix.wav")
        inputs += ["-i", src]
        maps += ["-map", f"{index}:a:0"]
        settings += [
            "-c:a:1",
            "flac",
            "-sample_fmt:a:1",
            "s32",
            "-bits_per_raw_sample:a:1",
            "24",
            "-metadata:s:a:1",
            "title=English dub",
            "-metadata:s:a:1",
            "language=eng",
            "-disposition:a:1",
            "0",
        ]
        index += 1
    if wants_text(d):
        for i, fmt in enumerate(("srt", "ass")):
            if fmt == "ass" and spec["results"]["language"].get("assAvailable") is False:
                require(not d.get("styled"), "Disable styled delivery or adjust cue times first.")
                continue
            name = "english." + fmt
            approved = result_file(spec, "language", name)
            copy = out / name
            shutil.copyfile(approved, copy)
            require_file(copy, spec["results"]["language"]["files"][name]["sha"])
            if i and not d.get("styled"):
                continue
            inputs += ["-f", fmt, "-i", copy]
            maps += ["-map", f"{index}:s:0"]
            settings += [
                f"-metadata:s:s:{i}",
                "language=eng",
                f"-metadata:s:s:{i}",
                "title=" + ("English (styled)" if i else "English"),
                f"-disposition:s:{i}",
                "0",
            ]
            index += 1
    ff(
        "-copyts",
        *inputs,
        *maps,
        *settings,
        "-avoid_negative_ts",
        "disabled",
        dest,
        why="Packaging failed. Check Matroska and FLAC support, selected tracks and available storage.",
    )


def cost(ep, results):
    d = ep["draft"]
    n = results.get("render", {}).get("files", {}).get("picture.mkv", {}).get("size", 0)
    if wants_mix(d):
        n += (
            results.get("mix", {})
            .get("files", {})
            .get("english-mix.wav", {})
            .get("size", 0)
        )
    return n + n // 8 + 128 * MIB


def mux(spec, out, report):
    ep = spec["episode"]
    d = ep["draft"]
    versions = spec["results"]
    verify_plan(ep, versions)
    origin = versions["render"]
    basis = versions["conform"]
    space(out, cost(ep, versions))
    report("Rechecking source identity and approvals", 4)
    original(spec)
    require(
        basis["sourceDigest"] == spec["asset"]["sha"],
        "Source identity differs from the approved conform.",
    )
    ref = result_file(spec, "render", "picture.mkv")
    report("Staging the selected tracks", 12)
    dest = out / "master.mkv"
    package(spec, ref, d, out, dest)
    report("Checking stream flags and program clock", 24)
    streams = inspect_streams(dest, d, origin)
    args = ["-i", dest]
    meta = info(args)
    measured = clock(args, meta)
    compare_clock(basis["clock"], measured)
    image = verify_video(origin, ref, dest, measured, d, report)
    report("Comparing all original packets and decoded samples", 74)
    packets = audio_digest(dest)
    require(
        packets == origin["sound"] == basis["sound"],
        "The mux changed original audio packets.",
    )
    samples = decoded_hash(args, 0)
    require(samples == basis["pcm24"], "The original audio changed on decode.")
    text = verify_text(d, dest, out, measured) if wants_text(d) else None
    report("Checking the English performance and placements", 87)
    dub = verify_english(spec, dest, measured) if wants_mix(d) else None
    report("Sealing the file and QC report", 93)
    receipt = dict(
        passed=True,
        clock=measured,
        sound=packets,
        pcm24=samples,
        sourceAudioMethod=basis["audioMethod"],
        originalLanguage=d.get("audioTag", "und"),
        subtitles=text["count"] if text else 0,
        streams=len(meta["tracks"]),
        size=meta["size"],
        source=spec["asset"]["sha"],
        inputVersions={k: v for k, v in ep["versions"].items() if k != "master"},
        mode=d["mode"],
        goal=intent(d),
        video=image,
        english=text,
        dub=dub,
        tracks=streams,
        decisions=signed_inputs(ep),
        masterSha256=digest(dest),
        masterBytes=dest.stat().st_size,
        technicalOnly=True,
    )
    record(out / "verification.json", receipt)
    return receipt
