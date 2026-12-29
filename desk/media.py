"""Conventional, model-free reference, render and readback stages."""

from __future__ import annotations

import hashlib
import json
import math
from fractions import Fraction as F
from pathlib import Path
import subprocess

from . import cadence
from .core import Problem, MIB, require, record, require_file, safe, space

ALLOWED_FORMATS = "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,avi,mpeg,mpegts,dvdvideo,wav,flac,mp3,ogg,aac,ac3,srt,ass"


def run(
    cmd,
    why="The selected media could not be decoded. Check the file, title, angle and audio stream.",
    timeout=86400,
):
    try:
        p = subprocess.run(
            [str(c) for c in cmd],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Problem(
            "A local media tool is unavailable or timed out. Check FFmpeg and FFprobe."
        ) from exc
    if p.returncode:
        import sys

        sys.stderr.buffer.write(p.stderr[-1800:])
        raise Problem(why)
    return p.stdout


def ff(
    *args,
    timeout=86400,
    why="Encoding failed. Check the selected streams, available disk space and codec support.",
):
    return run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-n",
            "-filter_threads",
            "3",
            "-filter_complex_threads",
            "3",
            *args,
        ],
        why=why,
        timeout=timeout,
    )


def source_args(path, d):
    args = ["-protocol_whitelist", "file,pipe", "-format_whitelist", ALLOWED_FORMATS]
    if path.suffix.lower() == ".iso":
        for tool in ("ffmpeg", "ffprobe"):
            require(
                b"dvdvideo" in run([tool, "-hide_banner", "-demuxers"], timeout=10),
                "This installation cannot navigate DVDs. Use a provisioned workstation or an authorized prepared movie.",
            )
        args += ["-f", "dvdvideo", "-title", d["title"], "-angle", d["angle"]]
    return [*args, "-i", path]


def probe(args, *extra):
    return json.loads(run(["ffprobe", "-v", "error", *extra, "-of", "json", *args]))


def ratio(value):
    s = F(value)
    return [s.numerator, s.denominator]


def info(args, audio=0):
    raw = probe(args, "-show_streams", "-show_format")
    streams = raw["streams"]
    vids = [s for s in streams if s["codec_type"] == "video"]
    tracks = [s for s in streams if s["codec_type"] == "audio"]
    require(
        vids and not vids[0].get("disposition", {}).get("attached_pic"),
        "Choose a movie with a real first picture stream.",
    )
    require(
        audio < len(tracks),
        "Choose a program with audio and a valid audio track, starting at 1.",
    )
    v = vids[0]
    a = tracks[audio]
    require(
        16 <= v["width"] <= 8192
        and 16 <= v["height"] <= 8192
        and v["width"] * v["height"] <= 34000000,
        "Unsupported picture dimensions.",
    )
    require(
        not any(s.get("tags", {}).get("encryption_scheme") for s in streams),
        "Use an authorized unencrypted source.",
    )
    require(
        not any(int(s.get("rotation", 0)) for s in v.get("side_data_list", [])),
        "Conform rotation before import.",
    )
    rate = (
        F(v["avg_frame_rate"])
        if v.get("avg_frame_rate", "0/0") not in ("0/0", "N/A")
        else F(v["r_frame_rate"])
    )
    require(1 <= rate <= 120, "Confirm the source frame rate before import.")
    sar = v.get("sample_aspect_ratio", "1:1")
    if sar in ("N/A", "0:1"):
        sar = "1:1"
    aspect = F(v["width"], v["height"]) * F(sar.replace(":", "/"))
    length = float(raw["format"].get("duration") or v.get("duration", 0))
    require(
        0 < length <= 8 * 3600 and F(1, 4) <= aspect <= 4,
        "Use one complete program of up to eight hours with a known runtime and geometry.",
    )
    require(1 <= int(a["channels"]) <= 8, "Select a supported program mix.")
    field = v.get("field_order", "unknown")
    return dict(
        fps=ratio(rate),
        timebase=ratio(v["time_base"]),
        size=[v["width"], v["height"]],
        sar=ratio(F(sar.replace(":", "/"))),
        aspect=ratio(aspect),
        duration=round(length * 1000),
        interlaced=field not in ("progressive", "unknown"),
        field=field,
        start=v.get("start_time", "0"),
        audioStart=a.get("start_time", "0"),
        audioClock=ratio(a["time_base"]),
        audioRate=int(a["sample_rate"]),
        channels=a["channels"],
        audioCodec=a["codec_name"],
        videoCodec=v["codec_name"],
        color={
            k: v.get(k, "unknown")
            for k in ("color_range", "color_space", "color_primaries", "color_transfer")
        },
        tracks=[
            dict(
                track=n,
                codec=s["codec_name"],
                channels=s["channels"],
                language=s.get("tags", {}).get("language", "und"),
            )
            for n, s in enumerate(tracks)
        ],
        subs=[
            dict(
                codec=s["codec_name"], language=s.get("tags", {}).get("language", "und"),
                forced=bool(s.get("disposition", {}).get("forced")),
                text=s["codec_name"] in ("subrip","webvtt","mov_text","ass","ssa","text")
            )
            for s in streams
            if s["codec_type"] == "subtitle"
        ],
    )


def lines(args, opts):
    cmd = ["ffprobe", "-v", "error", *opts, "-of", "compact=p=0:nk=0", *args]
    with subprocess.Popen(
        [str(i) for i in cmd],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            for line in proc.stdout:
                v = dict(
                    item.split("=", 1)
                    for item in line.decode("utf8", "replace").strip().split("|")
                    if "=" in item
                )
                if v:
                    yield v
        finally:
            if proc.poll() is None and not proc.stdout.closed:
                proc.stdout.close()
        require(
            proc.wait() == 0, "Frame inspection failed. Check for an incomplete file."
        )


def clock(args, meta, audio=0, allow_fields=False, *, tick_file=None):
    fps = F(*meta["fps"])
    tb = F(*meta["timebase"])
    n = 0
    first = None
    pts_digest = hashlib.sha256()
    for row in lines(
        args,
        [
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp,interlaced_frame",
        ],
    ):
        if "best_effort_timestamp" not in row:
            continue
        require(
            row["best_effort_timestamp"] != "N/A",
            "A picture has no timestamp. Prepare a timed reference.",
        )
        tick = int(row["best_effort_timestamp"])
        if first is None:
            first = tick
        require(
            abs((tick - first) * tb - n / fps) <= F(11, 10000),
            f"Variable or discontinuous picture clock at frame {n}. Conform before proceeding.",
        )
        require(
            allow_fields or row.get("interlaced_frame") != "1",
            "Field motion needs review. Choose a field treatment before proceeding.",
        )
        encoded = f"{n} {tick}\n".encode()
        pts_digest.update(encoded)
        if tick_file is not None:
            tick_file.write(encoded)
        n += 1
    require(
        n and 0 <= first * tb < 3, "Check the first picture time and program selection."
    )
    start = first * tb
    end = start + n / fps
    rate = meta["audioRate"]
    abt = F(*meta["audioClock"])
    a0 = None
    count = 0
    for row in lines(
        args,
        [
            "-select_streams",
            f"a:{audio}",
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp,nb_samples",
        ],
    ):
        if "nb_samples" not in row:
            continue
        require(
            row.get("best_effort_timestamp", "N/A") != "N/A",
            "Audio timestamps are incomplete.",
        )
        a = int(row["best_effort_timestamp"]) * abt
        if a0 is None:
            a0 = a
        require(
            abs((a - a0) - F(count, rate)) <= F(2, 1000),
            "The audio contains a gap or overlap. Conform the selected track first.",
        )
        count += int(row["nb_samples"])
    require(
        count and 0 <= a0 and 0 <= round(a0 * 48000) < 144000,
        "Check the first audio sample. Keep a nonnegative lead under three seconds.",
    )
    return dict(
        fps=ratio(fps),
        timebase=ratio(tb),
        firstPTS=first,
        firstFrame=0,
        frames=n,
        ptsDigest=pts_digest.hexdigest(),
        lead=round(start * 1000),
        end=round(end * 1000),
        endTime=ratio(end),
        audioStart=ratio(a0),
        audioSamples=count,
        audioRate=rate,
        audioDifferenceMs=round(float(a0 + F(count, rate) - end) * 1000, 5),
        aspect=meta["aspect"],
    )


def audio_digest(path, track=0):
    h = hashlib.sha256()
    count = 0
    for r in lines(
        path if isinstance(path, list) else ["-i", path],
        [
            "-select_streams",
            f"a:{track}",
            "-show_packets",
            "-show_entries",
            "packet=data_hash",
            "-show_data_hash",
            "sha256",
        ],
    ):
        if "data_hash" in r:
            h.update(r["data_hash"].encode())
            count += 1
    require(count, "Original audio packets could not be verified.")
    return dict(sha=h.hexdigest(), packets=count)


def result_file(spec, stage, name):
    jid = spec["episode"]["versions"][stage]
    f = safe(Path(spec["root"]), "editions", jid, name, file=True)
    require_file(f, spec["results"][stage]["files"][name]["sha"])
    return f


def original(spec):
    asset = spec["asset"]
    if asset.get("inbox"):
        f = safe(Path(spec["inbox"]), asset["file"], file=True)
    else:
        f = safe(Path(spec["root"]), "assets", asset["file"], file=True)
    require_file(f, asset["sha"])
    return f


def source_test(spec, out, report):
    d = spec["episode"]["draft"]
    f = original(spec)
    args = source_args(f, d)
    report("Reading program and audio tracks", 15)
    v = info(args, d["audio"])
    report("Preparing a listening sample", 40)
    ff(
        *args,
        "-map",
        "0:v:0",
        "-map",
        f"0:a:{d['audio']}",
        "-t",
        "12",
        "-vf",
        "scale=w='min(854,trunc(iw/2)*2)':h='max(2,round(ow/dar/2)*2)',setsar=1",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "veryfast",
        "-c:a",
        "aac",
        "-aac_coder",
        "fast",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        out / "sample.mp4",
    )
    v["fieldPreview"] = cadence.field_preview(args, out, v)
    # Conservative uncompressed working estimate plus one finished video.
    v["referenceBytes"] = int(
        v["duration"] / 1000 * float(F(*v["fps"])) * math.prod(v["size"]) * 2.25
        + 128 * MIB
    )
    return v | dict(
        selected=d["audio"],
        disc=f.suffix.lower() == ".iso",
        title=d["title"],
        angle=d["angle"],
        sourceDigest=spec["asset"]["sha"],
    )


def decoded_hash(args, track, filters=()):
    # Compare the exact 24-bit decoded samples, not merely the stream metadata.
    data = ff(
        "-copyts",
        *args,
        "-map",
        f"0:a:{track}",
        "-vn",
        *filters,
        "-c:a",
        "pcm_s24le",
        "-f",
        "hash",
        "-hash",
        "sha256",
        "-",
    )
    require(
        data.startswith(b"SHA256=") and len(data.strip()) == 71,
        "Cannot verify the decoded soundtrack.",
    )
    return data.decode().strip().split("=")[1]


def embedded(args, index, path):
    from .core import MAX_TEXT
    from .srt import entries

    ff("-copyts", *args, "-map", f"0:s:{index}", "-c:s", "srt", "-fs", str(MAX_TEXT + 1),
       "-avoid_negative_ts", "disabled", path, why="Cannot extract this subtitle stream. Reconfirm without the track.")
    require(path.stat().st_size < MAX_TEXT, "Embedded text exceeds the draft limit. Reconfirm without extraction.")
    count = sum(1 for _ in entries(path))
    require(0 < count <= 6000, "Select a track of up to 6000 cues.")
    return count


def prepare_reference(spec, out, report):
    d = spec["episode"]["draft"]
    analysis = spec["results"]["probe"]
    require(
        analysis["selected"] == d["audio"]
        and analysis["title"] == d["title"]
        and analysis["angle"] == d["angle"]
        and d["confirmed"],
        "Inspect the intended streams first.",
    )
    f = original(spec)
    space(out, analysis["referenceBytes"] * (2 if d["fields"] == "bob" else 1))
    args = source_args(f, d)
    report("Verifying frame timestamps and sample coverage", 5)
    with (out / "source.pts").open("xb") as ticks:
        src = clock(
            args, analysis, d["audio"], d["fields"] != "progressive", tick_file=ticks
        )
    require(
        abs(src["audioDifferenceMs"]) <= 2
        or (d.get("tail") is True
        and abs(src["audioDifferenceMs"]) <= 500),
        f"Sound ends {src['audioDifferenceMs']:+.2f} ms from picture. Review the tail before an explicit conform.",
    )
    reference = out / "reference.mkv"
    vf, rate_opts, expected, frame_map = cadence.transform(d, src)
    audio = ["-c:a", "copy"]
    filters = []
    target = src["audioSamples"]
    method = "original packets"
    if abs(src["audioDifferenceMs"]) > 2 or analysis["audioCodec"] in (
        "aac",
        "opus",
        "mp3",
        "vorbis",
    ):
        target = round((F(*src["endTime"]) - F(*src["audioStart"])) * src["audioRate"])
        filters = [
            "-af",
            f"apad=whole_len={target},atrim=end_sample={target},aformat=sample_fmts=s32",
        ]
        audio = [
            *filters,
            "-c:a",
            "flac",
            "-sample_fmt",
            "s32",
            "-bits_per_raw_sample",
            "24",
        ]
        method = "decoded PCM with documented padding or trim"
    report("Building a lossless program reference", 30)
    ff(
        "-copyts",
        *args,
        "-map",
        "0:v:0",
        "-map",
        f"0:a:{d['audio']}",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-vf",
        vf,
        *rate_opts,
        "-c:v",
        "ffv1",
        "-level",
        "3",
        "-threads",
        "4",
        "-g",
        "1",
        "-fps_mode",
        "passthrough",
        *audio,
        reference,
    )
    report("Measuring the decoded reference", 72)
    refargs = ["-i", reference]
    meta = info(refargs)
    with (out / "reference.pts").open("xb") as ticks:
        final = clock(refargs, meta, tick_file=ticks)
    compare_clock(expected, final, check_samples=False)
    require(
        abs(float(F(*src["audioStart"]) - F(*final["audioStart"]))) <= 0.0011,
        "Reference audio lead changed.",
    )
    audit = audio_digest(reference)
    if method == "original packets":
        require(
            audio_digest(args, d["audio"]) == audit,
            "Reference packet identity changed. Check the selected program.",
        )
    pcm = decoded_hash(args, d["audio"], filters)
    require(
        pcm == decoded_hash(refargs, 0) and final["audioSamples"] == target,
        "The decoded reference changed the selected performance.",
    )
    mapping = dict(
        audioDeltaSamples=target - src["audioSamples"],
        pcm24=pcm,
        sourceDigest=analysis["sourceDigest"],
        title=d["title"],
        angle=d["angle"],
        audio=d["audio"],
        source=src,
        clock=final,
        fieldDecision=d["fields"],
        map=frame_map,
        audioMethod=method,
        sound=audit,
    )
    if d.get("subtitleTrack") is not None:
        report("Extracting the selected subtitle stream", 82)
        index = d["subtitleTrack"]
        count = embedded(args, index, out/"embedded.srt")
        mapping["embedded"] = dict(analysis["subs"][index], index=index, count=count)
    report("Suggesting possible cuts", 85)
    cuts, limited = cadence.scene_cuts(reference, final)
    mapping.update(suggested=cuts, truncated=limited, localSize=meta["size"], filter=vf)
    from .envelope import write_peaks

    report("Reading the selected audio waveform", 93)
    mapping["waveform"] = write_peaks(reference, final, out / "envelope.bin")
    record(out / "clock.json", mapping)
    return mapping


def compare_clock(expected, measured, check_samples=True):
    require(
        expected["frames"] == measured["frames"]
        and expected["fps"] == measured["fps"]
        and abs(F(*expected["aspect"]) - F(*measured["aspect"])) < F(1, 1000)
        and abs(expected["lead"] - measured["lead"]) <= 1,
        "The decoded picture clock or aspect changed. Keep the earlier version.",
    )
    require(
        abs(measured["audioDifferenceMs"]) <= 2,
        "Sound does not cover the decoded picture to within two milliseconds.",
    )
    if check_samples:
        require(
            expected["audioRate"] == measured["audioRate"]
            and expected["audioSamples"] == measured["audioSamples"]
            and abs(F(*expected["audioStart"]) - F(*measured["audioStart"]))
            <= F(1, 1000),
            "The selected audio changed timing or sample count.",
        )


def dimensions(meta, d):
    aspect = F(*meta["aspect"])
    height = d["size"] or meta["size"][1]
    width = 2 * round(height * aspect / 2)
    require(
        16 <= width <= 8192 and height % 2 == 0, "Choose an even, supported resolution."
    )
    return width, height


def pixel_aspect(aspect, w, h):
    # Preserve the display shape when an ideal square-pixel width is odd or fractional.
    desired = (F(*aspect) * F(h, w)).limit_denominator(32000)
    return f"setsar=sar={desired.numerator}/{desired.denominator}:max=65535"


def stamp(ms, separator=","):
    return "%02d:%02d:%02d%s%03d" % (
        ms // 3600000,
        ms // 60000 % 60,
        ms // 1000 % 60,
        separator,
        ms % 1000,
    )


def srt(rows):
    return (
        "\n\n".join(
            f"{i}\n{stamp(c['in'])} --> {stamp(c['out'])}\n{c['en']}"
            for i, c in enumerate(rows, 1)
        )
        + "\n"
    )


def run_stage(spec, out, report):
    from .picture import render
    from .master import mux
    from .conversions import KINDS, convert

    if spec["kind"] in KINDS:
        return convert(spec, out, report)
    from . import language, sound

    return {
        "probe": source_test,
        "conform": prepare_reference,
        "sample": render,
        "render": render,
        "transcript": language.listen,
        "translation": language.translate,
        "language": language.prepare,
        "take": sound.produce,
        "mix": sound.mix,
        "master": mux,
    }[spec["kind"]](spec, out, report)


def comparison(spec, out, ref, picture, report, subs=None, controls=None):
    """Use the published importer and the existing validated review schema."""
    import sys
    from .core import APP, read

    sys.path.insert(0, str(APP / "tools"))
    from import_cut import prepare

    report("Building the synchronized review", 85)
    folder = out.parent / "snapshot"
    ep = spec["episode"]
    prepare(
        ref,
        folder,
        "C" + ep["id"],
        ep["name"],
        [*(controls or []), ("Treatment", picture)],
        subs,
        ep["language"],
        ep["name"],
        measured_grid=True,
    )
    catalog = read(folder / "catalog.json")
    catalog["edition"] = spec["id"]
    catalog["episode"] = ep["id"]
    record(out / "catalog.json", catalog)
    (folder / "review.mp4").rename(out / "review.mp4")
