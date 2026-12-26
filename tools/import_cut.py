"""Create a portable review project for a new, editorially locked constant-rate cut."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

from review_media import digest, ensure, peaks, run

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import ID, Project


def captions(path, key, origin, duration):
    if not path:
        return []
    fields = path.read_text(encoding="utf-8-sig").replace("\r", "").strip()
    pattern = re.compile(r"(\d\d+):([0-5]\d):([0-5]\d)[,.](\d{3})")

    def millis(stamp):
        match = pattern.fullmatch(stamp.strip())
        ensure(match, "Use plain SRT times with milliseconds.")
        h, m, s, ms = map(int, match.groups())
        return ((h * 60 + m) * 60 + s) * 1000 + ms

    rows = []
    end = origin
    for n, raw in enumerate(re.split(r"\n[ \t]*\n", fields), 1):
        lines = raw.splitlines()
        if lines and lines[0].isdecimal():
            lines.pop(0)
        ensure(len(lines) > 1 and lines[0].count("-->") == 1, f"Invalid SRT block {n}")
        start, stop = (millis(part) for part in lines[0].split("-->"))
        en = "\n".join(lines[1:]).strip()
        ensure(
            en and not re.search(r"<[^>]+>|\{\\", en),
            f"Provide a plain English export for cue {n}",
        )
        ensure(
            end <= start < stop <= duration + 1, f"Overlapping or out-of-bounds cue {n}"
        )
        rows.append(
            {
                "id": f"{key}-{n:04}",
                "in": start,
                "out": stop,
                "en": en,
                "who": "Dialogue",
                "zh": "",
                "style": "Dialogue",
                "chapter": "Program",
            }
        )
        end = stop
    return rows


def verified_rate(video, pts):
    """Some Matroska probes estimate the average from rounded packet durations."""
    candidates = []
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            rate = Fraction(video[key])
        except (KeyError, ValueError, ZeroDivisionError):
            continue
        if 1 <= rate <= 120 and rate not in candidates:
            candidates.append(rate)
    ensure(candidates, "Invalid input frame rate")
    # Consider a broadcast rate only when the probe already indicates it.
    # Every decoded timestamp must still land on the same grid.
    for n in (24000, 30000, 60000, 120000):
        standard = Fraction(n, 1001)
        if standard not in candidates and any(
            abs(r / standard - 1) < Fraction(1, 2000) for r in candidates
        ):
            candidates.append(standard)

    def deviation(rate):
        interval = 1 / float(rate)
        return max((abs(t - pts[0] - i * interval), i) for i, t in enumerate(pts))

    fps = min(candidates, key=lambda rate: deviation(rate)[0])
    error, index = deviation(fps)
    ensure(
        error < 0.0011,
        f"Variable or discontinuous clock near frame {index}. Reconcile the cut before import.",
    )
    return fps


def inspect(path, reference=False):
    probe = json.loads(
        run("ffprobe", "-v", "error", "-show_streams", "-of", "json", path)
    )
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    audio = next((s for s in probe["streams"] if s["codec_type"] == "audio"), None)
    ensure(not reference or audio, "A reference audio track is required")
    ensure(
        video.get("field_order", "unknown") in ("unknown", "progressive"),
        "Confirm cadence and prepare a progressive review source first.",
    )
    sar = video.get("sample_aspect_ratio", "1:1")
    if sar in ("N/A", "0:1"):
        sar = "1:1"
    aspect = Fraction(video["width"], video["height"]) * Fraction(sar.replace(":", "/"))
    frames = json.loads(
        run(
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp_time,interlaced_frame",
            "-of",
            "json",
            path,
        )
    )["frames"]
    ensure(frames, "No decoded picture to verify.")
    ensure(
        not any(f.get("interlaced_frame") for f in frames),
        "Field motion needs a source decision",
    )
    pts = [float(f["best_effort_timestamp_time"]) for f in frames]
    start = pts[0]
    fps = verified_rate(video, pts)
    a0 = float(audio.get("start_time", start)) if audio else start
    ensure(
        not reference or min(start, a0) >= -0.001,
        "Conform negative source timestamps before importing",
    )
    return fps, aspect, len(frames), round(start * 1000), round(a0 * 1000)


def coverage(path, duration):
    """Verify sample continuity before aligning the preview to the file-zero clock."""
    info = json.loads(
        run(
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_frames",
            "-show_entries",
            "stream=sample_rate,start_time,duration:frame=best_effort_timestamp_time,nb_samples,duration_time",
            "-of",
            "json",
            path,
        )
    )
    frames = info["frames"]
    ensure(frames, "No decoded audio to verify")
    stream = info["streams"][0]
    rate = int(stream["sample_rate"])
    start = Fraction(frames[0]["best_effort_timestamp_time"])
    tolerance = Fraction(
        2, 1000
    )  # millisecond containers round adjacent packet timestamps
    samples = 0
    for n, frame in enumerate(frames):
        timestamp = Fraction(frame["best_effort_timestamp_time"])
        ensure(
            abs(timestamp - start - Fraction(samples, rate)) <= tolerance,
            f"Audio gap or overlap near packet {n}. Conform the first audio stream before import.",
        )
        samples += int(frame["nb_samples"])
    decoded_end = start + Fraction(samples, rate)
    end = decoded_end
    if stream.get("duration") and stream["duration"] != "N/A":
        declared = Fraction(stream.get("start_time", str(start))) + Fraction(
            stream["duration"]
        )
        # An edit list may discard codec padding on the last decoded packet.
        if (
            0
            <= decoded_end - declared
            <= Fraction(frames[-1]["nb_samples"], rate) + tolerance
        ):
            end = declared
    # The preview delay and ledger use integer samples. Reject rounding up
    # to three seconds here, before creating any output.
    start_samples = round(start * 48000)
    ensure(
        start >= 0 and 0 <= start_samples < 144000,
        f"Decoded audio starts at {float(start * 1000):.3f} ms. Use a nonnegative start rounding to 0 through 143999 samples at 48 kHz.",
    )
    error = end - Fraction(duration, 1000)
    ensure(
        abs(error) <= tolerance,
        f"Audio and picture ends differ by {float(error * 1000):.1f} ms. Conform silence or tails explicitly before importing.",
    )
    return {
        "startSamples48k": start_samples,
        "decodedSamples": samples,
        "rate": rate,
        "endMs": round(end * 1000),
        "pictureEndMs": duration,
    }


def prepare(
    source,
    destination,
    key,
    title,
    pictures,
    subs,
    language,
    project_name,
    *,
    measured_grid=False,
):
    ensure(ID.fullmatch(key) and len(key) <= 60, "Use a short, filename-safe cut ID")
    ensure(
        title.strip() and project_name.strip() and language.strip(),
        "Name the project, performance and cut",
    )
    ensure(len(pictures) <= 3, "Compare up to three treatments to one source")
    fps, aspect, count, lead, a0 = inspect(source, reference=True)
    ensure(
        0 <= lead < 3000 and 0 <= a0 < 3000,
        "Conform the file origin to a short, known lead first",
    )
    paths = [source]
    variants = {"a": "Source"}
    for n, (label, path) in enumerate(pictures):
        ensure(
            label.strip() and label not in variants.values(),
            "Each treatment needs a distinct label",
        )
        fps2, aspect2, count2, lead2, _ = inspect(path)
        ensure(
            (fps, count, lead) == (fps2, count2, lead2)
            and abs(float(aspect2 - aspect)) < 0.002,
            "Different frame count, lead, dimensions or cadence. Align before comparing.",
        )
        paths.append(path)
        variants[chr(98 + n)] = label
    duration = lead + int(Fraction(count * 1000, 1) / fps + Fraction(1, 2))
    source_audio = coverage(source, duration)
    rows = captions(subs, key, lead, duration)
    height = min(720, 2 * round(640 / max(float(aspect), 0.5)))
    width = 2 * round(height * float(aspect) / 2)
    ensure(min(width, height) >= 96, "Unexpected display geometry")
    columns = min(2, len(paths))
    destination.mkdir(parents=True, exist_ok=False)
    out = destination / "review.mp4"
    args = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
    filters = []
    # Production references have a validated constant clock. Resolve Matroska
    # millisecond rounding once, instead of deriving a new rate from the last PTS.
    import math

    scale = math.lcm(90000, fps.numerator) if measured_grid else 90000
    ensure(scale <= 2000000000, "Unsupported review timebase")
    ticks = (
        f"N*{scale * fps.denominator // fps.numerator}"
        if measured_grid
        else "PTS-STARTPTS"
    )
    for k, path in enumerate(paths):
        args += ["-i", str(path)]
        filters.append(
            f"[{k}:v:0]scale={width}:{height}:flags=lanczos,setsar=1,format=yuv420p,"
            f"settb=1/{scale},setpts={ticks}+{scale // 1000 * lead}[v{k}]"
        )
    label = "[v0]"
    if len(paths) > 1:
        tiles = "".join(f"[v{k}]" for k in range(len(paths)))
        layout = "|".join(
            f"{k % columns * width}_{k // columns * height}" for k in range(len(paths))
        )
        filters.append(
            f"{tiles}xstack=inputs={len(paths)}:fill=black:layout={layout}:shortest=1[video]"
        )
        label = "[video]"
    # Pad a real late start with silence. Only codec padding / <=2 ms of
    # terminal rounding is conformed after coverage() has passed.
    length = duration * 48
    delay = source_audio["startSamples48k"]
    filters.append(
        f"[0:a:0]aresample=48000,asetpts=PTS-STARTPTS,adelay={delay}S:all=1,"
        f"apad=whole_len={length},atrim=end_sample={length}[sound]"
    )
    subprocess.run(
        args
        + [
            "-filter_complex",
            ";".join(filters),
            "-map",
            label,
            "-map",
            "[sound]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-threads",
            "6",
            "-crf",
            "15",
            "-g",
            str(max(1, round(float(fps)))),
            "-bf",
            "0",
            "-fps_mode",
            "passthrough",
            "-enc_time_base",
            f"1:{scale}",
            "-video_track_timescale",
            str(scale),
            # xstack may drop the duration of the last packet on FFmpeg 7.1.
            # Assign the exact duration of a validated frame at the encoder timebase.
            # Timestamps, source frame order and the readback checks are unchanged.
            *(
                ["-bsf:v", f"setts=duration={scale * fps.denominator // fps.numerator}"]
                if measured_grid
                else []
            ),
            "-c:a",
            "aac",
            # A quiet mono track with a short transient stalled the default
            # AAC search on FFmpeg 9.1. This is only the review proxy.
            "-aac_coder",
            "fast",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(out),
        ],
        check=True,
    )
    outfps, _, length, t0, _ = inspect(out, reference=True)
    ensure(
        length == count and t0 == lead and abs(float(outfps - fps)) < 0.002,
        "Encoded video clock changed",
    )
    preview_audio = coverage(out, duration)
    ensure(preview_audio["startSamples48k"] == 0, "Preview audio did not start at zero")
    sha = digest(out)
    item = {
        "key": key,
        "parent": key,
        "title": title,
        "edition": "Review",
        "start": 0,
        "stop": count,
        "pts": lead,
        "duration": duration,
        "fps": [fps.numerator, fps.denominator],
        "aspect": [aspect.numerator, aspect.denominator],
        "variants": variants,
        "primary": list(variants)[-1],
        "rows": rows,
        "shots": [],
        "issues": [],
        "chapters": [],
        "columns": columns,
        "audio": language,
        "waveform": peaks(out, duration),
    }
    catalog = {
        "schema": 1,
        "id": "cut-" + sha[:20],
        "name": project_name,
        "language": language,
        "notes": [],
        "terms": [],
        "items": [item],
        "initial": {"key": key, "frame": 0, "variant": item["primary"]},
    }
    private = {
        "catalog": catalog,
        "movies": {key: ["library", out.name, sha]},
        "plates": {},
        "coverage": {key: {"source": source_audio, "preview": preview_audio}},
        "inputs": [digest(p) for p in paths],
        "subtitles": digest(subs) if subs else None,
    }
    (destination / "catalog.json").write_text(
        json.dumps(private, ensure_ascii=False), encoding="utf-8"
    )
    Project(destination, {}, verify=True)
    print(
        f"Verified {count} frames at {fps}, {len(paths)} versions and {len(rows)} text cues."
    )
    print(
        "Check the original performance, three sync anchors, cuts and ending by ear before use."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        type=Path,
        help="Progressive reference movie with the chosen performance first",
    )
    parser.add_argument("destination", type=Path)
    parser.add_argument("--key", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--language", required=True)
    parser.add_argument(
        "--variant", action="append", nargs=2, default=[], metavar=("LABEL", "MOVIE")
    )
    parser.add_argument(
        "--english", type=Path, help="Plain UTF-8 SRT on this exact file clock"
    )
    args = parser.parse_args()
    prepare(
        args.source,
        args.destination,
        args.key,
        args.title,
        [(k, Path(v)) for k, v in args.variant],
        args.english,
        args.language,
        args.project,
    )
