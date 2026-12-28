"""Stream one replacement at a time. Reuse only identical, verified shot ranges."""

from __future__ import annotations
from fractions import Fraction as F
from itertools import pairwise
from pathlib import Path
import math
import subprocess
from .core import (
    MIB,
    Problem,
    code,
    digest,
    fingerprint,
    read,
    record,
    require,
    require_file,
    safe,
    space,
)
from .detail import assess, decoding, position, seek
from .media import (
    pixel_aspect,
    audio_digest,
    clock,
    compare_clock,
    comparison,
    dimensions,
    ff,
    info,
    lines,
    probe,
    result_file,
)
from .providers import SpatialSession
from . import regions
from .treatments import REPAIRS, repair_graph
from .treatments import SYNTH, sample_range, sections


def rate(value):
    return f"{value[0]}/{value[1]}"


def look(meta):
    color = meta["color"]
    require(
        color["color_transfer"] not in ("smpte2084", "arib-std-b67")
        and color["color_space"] not in ("bt2020nc", "bt2020c"),
        "Keep this HDR or wide-gamut program in the archive. Prepare a reviewed SDR conform before processing.",
    )
    matrix = color["color_space"]
    require(
        matrix
        in (
            "unknown",
            "unspecified",
            "bt709",
            "smpte170m",
            "bt470bg",
            "fcc",
            "smpte240m",
        ),
        "Confirm the color matrix before processing.",
    )
    if matrix in ("unknown", "unspecified"):
        matrix = "bt709" if meta["size"][1] > 576 else "bt601"
    return matrix


def inspect_correction(spec, shot, origin):
    asset = spec["corrections"][shot["replacement"]]
    path = safe(Path(spec["root"]), "assets", asset["file"], file=True)
    require_file(path, asset["sha"])
    from .media import source_args

    src = source_args(path, {})
    streams = probe(src, "-show_streams")["streams"]
    videos = [x for x in streams if x["codec_type"] == "video"]
    require(len(videos) == 1, "Import one progressive picture for this shot.")
    video = videos[0]
    start = None
    try:
        rotations = [int(s.get("rotation", 0)) for s in video.get("side_data_list", [])]
        measured_rate = F(video.get("avg_frame_rate", "0/0"))
        ticks = F(video.get("time_base", "0/0"))
        sar = video.get("sample_aspect_ratio", "1:1")
        dar = F(video["width"], video["height"]) * F(
            sar.replace(":", "/") if sar not in ("N/A", "0:1") else "1"
        )
    except (
        KeyError,
        TypeError,
        AttributeError,
        ValueError,
        ZeroDivisionError,
        OverflowError,
    ) as exc:
        raise Problem(
            "Supply a corrected shot with a known orientation, aspect and frame rate."
        ) from exc
    require(
        not any(rotations)
        and ticks > 0
        and video["width"] * video["height"] <= 8500000,
        "Conform the corrected shot orientation or raster first.",
    )
    fps = F(*origin["fps"])
    require(
        abs(F(*origin["aspect"]) - dar) <= F(1, 1000) and measured_rate == fps,
        "This replacement has a different shape or frame rate.",
    )
    count = 0
    for r in lines(
        src,
        [
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp,interlaced_frame",
        ],
    ):
        if "best_effort_timestamp" not in r:
            continue
        try:
            t = int(r["best_effort_timestamp"]) * ticks
        except (ValueError, TypeError) as exc:
            raise Problem("Supply a timestamp for each corrected frame.") from exc
        if start is None:
            start = t
        require(
            abs(t - start - count / fps) <= F(11, 10000)
            and r.get("interlaced_frame") != "1",
            "Corrected shot cadence or fields changed.",
        )
        count += 1
        require(
            count <= shot["end"] - shot["first"],
            "The replacement is too long. Trim at the reviewed cut.",
        )
    require(
        count == shot["end"] - shot["first"],
        "The correction does not cover every frame of the selected shot.",
    )
    return src, look(
        {
            "size": [video["width"], video["height"]],
            "color": {
                k: video.get(k, "unknown") for k in ("color_space", "color_transfer")
            },
        }
    )


def options():
    return [
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-threads",
        "4",
        "-crf",
        "14",
        "-pix_fmt",
        "yuv420p",
        "-bf",
        "0",
        "-g",
        "48",
        "-flags",
        "+cgop",
        "-x264-params",
        "open-gop=0:repeat-headers=1",
        "-colorspace",
        "bt709",
        "-color_range",
        "tv",
        "-f",
        "h264",
    ]


def shaped(region):
    return region.get("polygon") or region.get("ellipse") or region.get("retain", 100) < 100


def stream_masks(args, areas, part, source, target):
    """Bound memory to one raster. Supply a full-range mask for each YUV plane."""
    command = [
        "ffmpeg", "-nostdin", "-n", "-v", "error", "-xerror",
        "-filter_complex_threads", "3", *args,
    ]
    moving = any(len(area.get("keys", [])) > 1 for area in areas)
    with subprocess.Popen(list(map(str, command)), stdin=subprocess.PIPE) as proc:
        try:
            plane = None
            for index in range(part["a"], part["b"]):
                if plane is None or moving:
                    plane = regions.mask(areas, index, source, target).tobytes()
                for _ in range(3):
                    proc.stdin.write(plane)
            proc.stdin.close()
            require(proc.wait(timeout=120) == 0, "The regional blend could not be encoded.")
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Problem("Check FFmpeg maskedmerge support and available space.") from exc
        finally:
            if proc.poll() is None:
                proc.kill()


def encode_neural(
    shot, proc, ref, clock0, source_size, target, part, session, strength, matrix
):
    from PIL import Image, ImageDraw, ImageFilter

    w, h = target
    sw, sh = source_size
    try:
        args, trim = seek(ref, clock0, part["a"])
        args += ["-vf", f"{trim},scale=iw:ih:in_color_matrix={matrix},format=rgb24"]
        shaped_areas = any(shaped(r) for r in shot["areas"])

        def protected(frame):
            if shaped_areas:
                return regions.mask(shot["areas"], frame, source_size, target)
            if not shot["areas"]:
                return None
            from PIL import ImageChops
            mask = Image.new("L", target, 0)
            for region in shot["areas"]:
                r = regions.at(region, frame)
                box = (
                    math.floor(w * r["x"] / sw), math.floor(h * r["y"] / sh),
                    math.ceil(w * (r["x"] + r["w"]) / sw) - 1,
                    math.ceil(h * (r["y"] + r["h"]) / sh) - 1,
                )
                layer = Image.new("L", target, 0)
                margin = math.ceil(region.get("feather", 2) * w / sw)
                if margin:
                    ImageDraw.Draw(layer).rectangle(
                        [box[0]-margin, box[1]-margin, box[2]+margin, box[3]+margin], fill=255
                    )
                    layer = layer.filter(ImageFilter.GaussianBlur(max(1, margin/2)))
                ImageDraw.Draw(layer).rectangle(box, fill=255)
                mask = ImageChops.lighter(mask, layer)
            return mask
        moving = any(r.get("keys") for r in shot["areas"])
        mask = None if moving else protected(part["a"])
        with decoding(args, part["b"] - part["a"], sw * sh * 3, "rgb24") as frames:
            for index, raw in enumerate(frames, part["a"]):
                if moving:
                    mask = protected(index)
                original = Image.frombytes("RGB", source_size, raw).resize(
                    (w, h), Image.Resampling.LANCZOS
                )
                candidate = Image.frombytes(
                    "RGB", target, session.enhance(part["use"], raw)
                )
                image = Image.blend(original, candidate, strength / 100)
                if mask is not None:
                    image.paste(original, (0, 0), mask)
                proc.stdin.write(image.tobytes())
                proc.stdin.flush()
        proc.stdin.close()
        require(
            proc.wait(timeout=120) == 0,
            "Neural frame encoding failed. Check available storage.",
        )
    finally:
        if proc.poll() is None:
            proc.kill()
        if not proc.stdin.closed:
            try:
                proc.stdin.close()
            except OSError:
                pass
        proc.wait(timeout=10)


def encode_part(spec, part, seg, ref, clock0, source_size, target, session, matrix):
    p = part
    shot = p["shot"]
    mode = p["use"]
    w, h = target
    n = p["b"] - p["a"]
    d = spec["episode"]["draft"]
    fps = rate(clock0["fps"])
    if mode in SYNTH:
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-xerror",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{w}x{h}",
            "-framerate",
            fps,
            "-i",
            "pipe:0",
            "-vf",
            "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p,"
            + pixel_aspect(clock0["aspect"], w, h),
            *options(),
            seg,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        encode_neural(
            shot,
            proc,
            ref,
            clock0,
            source_size,
            target,
            p,
            session,
            d["strength"],
            matrix,
        )
    else:
        args, trim = seek(ref, clock0, p["a"])
        original = matrix
        if mode in ("artist", "lab"):
            args, matrix = inspect_correction(spec, shot, clock0)
            trim = f"trim=start_frame={p['a'] - shot['first']},setpts=PTS-STARTPTS"

        def scale(m):
            return f"scale={w}:{h}:flags=lanczos+accurate_rnd:in_color_matrix={m}:out_color_matrix=bt709:out_range=tv,{pixel_aspect(clock0['aspect'], w, h)},format=yuv420p"

        if mode in REPAIRS:
            if mode == "deflicker":
                require(n >= 5 and n <= 1200 and p["a"] == shot["first"] and p["b"] == shot["end"],
                        "Deflicker needs one complete shot of 5 to 1200 frames, including in the sample.")
            if mode == "scratch":
                require(shot["areas"], "Scratch repair must be localized.")
            trim += f",trim=end_frame={n}," + repair_graph(mode, shot)
        chain = f"{trim},{scale(matrix)}"
        if mode == "clean":
            chain += ",unsharp=3:3:0.15:3:3:0"
        if mode == "soft":
            chain += ",hqdn3d=1.1:0.8:0:0"
        pipe = False
        if mode != "scale" and shot["areas"]:
            extra, t = seek(ref, clock0, p["a"])
            args += extra
            pipe = mode == "scratch" or any(shaped(r) for r in shot["areas"])
            # Evaluate the protection mask in full-size planes, including chroma.
            # Both inputs were verified by frame. Frame-sync must never pick
            # the previous frame's region because one source rounds 41.708 ms to 42.
            num, den = clock0["fps"]
            sync = f"settb=1/{num},setpts=N*{den}"
            blend = (
                f"[0:v:0]{chain},format=yuv444p,{sync}[changed];"
                f"[1:v:0]{t},{scale(original)},format=yuv444p,{sync}[base];"
            )
            if pipe:
                args += [
                    "-f", "rawvideo", "-pixel_format", "yuv444p", "-video_size",
                    f"{w}x{h}", "-framerate", fps, "-i", "pipe:0",
                ]
                order = "[base][changed]" if mode == "scratch" else "[changed][base]"
                blend += f"[2:v:0]{sync}[mask];{order}[mask]maskedmerge,format=yuv420p[out]"
            else:
                alpha = regions.expression(shot["areas"], p["a"], source_size, target)
                blend += f"[changed][base]blend=all_expr='{alpha}':shortest=1,format=yuv420p[out]"
            filters = ["-filter_complex", blend, "-map", "[out]"]
        else:
            filters = ["-map", "0:v:0", "-vf", chain]
        command = [
            *args,
            *filters,
            "-an",
            "-sn",
            "-frames:v",
            n,
            "-fps_mode",
            "passthrough",
            *options(),
            seg,
        ]
        if pipe:
            stream_masks(command, shot["areas"], p, source_size, target)
        else:
            ff(*command)
    decoded = probe(
        ["-framerate", fps, "-f", "h264", "-i", seg],
        "-select_streams",
        "v:0",
        "-count_frames",
        "-show_streams",
    )["streams"][0]
    require(
        int(decoded["nb_read_frames"]) == n
        and [decoded["width"], decoded["height"]] == list(target),
        "A shot changed duration or dimensions.",
    )


def assemble(paths, clock0, source, target):
    # Each elementary stream starts with its own SPS, PPS and closed IDR.
    # Derive the new packet clock from the global frame count, never by adding
    # individually rounded shot durations.
    fps = rate(clock0["fps"])
    lead = F(clock0["firstPTS"]) * F(*clock0["timebase"])
    args = [
        "ffmpeg",
        "-nostdin",
        "-xerror",
        "-v",
        "error",
        "-n",
        "-copyts",
        "-fflags",
        "+genpts",
        "-framerate",
        fps,
        "-f",
        "h264",
        "-i",
        "pipe:0",
        "-i",
        source,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c",
        "copy",
        "-bsf:v",
        f"setts=ts=round(({float(lead)}+N*{clock0['fps'][1]}/{clock0['fps'][0]})/TB):duration=round({clock0['fps'][1]}/{clock0['fps'][0]}/TB)",
        "-avoid_negative_ts",
        "disabled",
        target,
    ]
    p = subprocess.Popen(args, stdin=subprocess.PIPE)
    try:
        for path, sha in paths:
            require_file(path, sha)
            with path.open("rb") as f:
                while chunk := f.read(2 * MIB):
                    p.stdin.write(chunk)
        p.stdin.close()
        require(p.wait(timeout=180) == 0, "Could not assemble the selected shots.")
    finally:
        if p.poll() is None:
            p.kill()
        if not p.stdin.closed:
            try:
                p.stdin.close()
            except OSError:
                pass
        p.wait(timeout=10)


def slice_reference(ref, clock0, a, b, out):
    if a == 0 and b == clock0["frames"]:
        return ref, clock0
    path = out / "excerpt.mkv"
    start = position(clock0, a)
    fps = F(*clock0["fps"])
    length = (b - a) / fps
    args, trim = seek(ref, clock0, a)
    vf = f"[0:v:0]{trim},trim=end_frame={b - a}[v]"
    # Silence only in the comparison slice. The final master always takes its
    # performance from the measured complete reference.
    audio = F(*clock0["audioStart"])
    at = round(max(0, start - audio) * clock0["audioRate"])
    wait = round(max(0, audio - start) * clock0["audioRate"])
    count = round(length * clock0["audioRate"])
    af = f"[1:a:0]atrim=start_sample={at},asetpts=PTS-STARTPTS,adelay={wait}S:all=1,apad=whole_len={count},atrim=end_sample={count}[a]"
    ff(
        *args,
        "-i",
        ref,
        "-filter_complex",
        vf + ";" + af,
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "ffv1",
        "-g",
        "1",
        "-threads",
        "4",
        "-fps_mode",
        "passthrough",
        "-enc_time_base:v",
        f"1:{math.lcm(1000, fps.numerator)}",
        "-c:a",
        "flac",
        path,
    )
    measured = clock(["-i", path], info(["-i", path]))
    require(
        measured["frames"] == b - a
        and measured["fps"] == clock0["fps"]
        and measured["lead"] == 0
        and abs(measured["audioDifferenceMs"]) <= 2,
        "The comparison range is incomplete. Check the source clock.",
    )
    return path, measured


def cached(folder, key):
    target = safe(folder, key)
    if not target.exists():
        return None
    meta = read(safe(target, "metrics.json", file=True))
    seg = safe(target, "shot.h264", file=True)
    require(
        meta["key"] == key and digest(seg) == meta["sha"],
        "The saved shot changed. Recover the verified cache or choose a new version.",
    )
    return seg, meta


def recipe_parts(spec, source, a, b, target, matrix):
    ep = spec["episode"]
    d = ep["draft"]
    basis = dict(
        schema=3,
        engine={
            name: digest(Path(__file__).with_name(name))
            for name in (
                "picture.py",
                "detail.py",
                "regions.py",
                "treatments.py",
                "media.py",
                "providers.py",
                "neural.py",
            )
        },
        source=source["files"]["reference.mkv"]["sha"],
        size=list(target),
        matrix=matrix,
        fps=source["clock"]["fps"],
    )
    parts = []
    for i, shot in enumerate(sections(d, source["clock"]["frames"])):
        lo = max(a, shot["first"])
        hi = min(b, shot["end"])
        if hi <= lo:
            continue
        use = shot["use"] if shot["use"] != "default" else d["treatment"]
        for low in range(lo, hi, 1200):
            p = dict(a=low, b=min(low + 1200, hi), shot=shot, use=use)
            mix = (
                dict(model=d["models"][use], strength=d["strength"])
                if use in SYNTH
                else {}
            )
            parts.append(dict(**p, index=i, key=fingerprint([basis, p, mix])))
    return parts


def render(spec, out, report):
    ep = spec["episode"]
    d = ep["draft"]
    origin = spec["results"]["conform"]
    sample = spec["kind"] == "sample"
    c = origin["clock"]
    a, b = sample_range(c, d) if sample else (0, c["frames"])
    source_size = tuple(origin["localSize"])
    target = dimensions(spec["results"]["probe"], d)
    archive = d["treatment"] == "archive"
    if archive:
        target = source_size
    require(
        not d["models"] or math.prod(source_size) <= 2100000,
        "Use an SD or HD source for the tiled spatial model.",
    )
    require(math.prod(target) <= 8500000, "Choose a raster up to UHD.")
    ref = result_file(spec, "conform", "reference.mkv")
    matrix = None if archive else look(spec["results"]["probe"])
    # Conservative per-picture allowance for elementary, muxed and comparison media.
    # Maintain a reserve throughout; no automatic deletion or reuse of unverified data.
    need = (
        (ref.stat().st_size if archive else int((b - a) * math.prod(target) * 0.95))
        + int((b - a) * 18000)
        + 144 * MIB
    )
    if sample:
        need += int((b - a) * math.prod(source_size) * 2.5)
    space(out, need)
    report(
        "Preparing the comparison range"
        if sample
        else "Checking the approved settings",
        5,
    )
    excerpt, expected = (
        slice_reference(ref, c, a, b, out.parent) if sample else (ref, c)
    )
    dest = out / "picture.mkv"
    summary = []
    warnings = []
    measurements = {}
    if archive:
        ff(
            "-copyts",
            "-i",
            excerpt,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-c",
            "copy",
            dest,
        )
    else:
        parts = recipe_parts(spec, origin, a, b, target, matrix)
        require(
            parts
            and parts[0]["a"] == a
            and parts[-1]["b"] == b
            and all(x["b"] == y["a"] for x, y in pairwise(parts)),
            "Incomplete shot coverage.",
        )
        folder = safe(Path(spec["root"]), "shots", ep["id"])
        folder.mkdir(exist_ok=True, parents=True)
        done = {}
        completed = 0
        # Group local models by identity to avoid reloading between alternating shots.
        with SpatialSession(spec, d["models"], source_size, target) as session:
            for p in sorted(parts, key=lambda z: z["use"]):
                key = p["key"]
                n = p["b"] - p["a"]
                report(
                    f"Checking shot {p['index'] + 1} · {completed} of {b - a} frames",
                    7 + 67 * completed / (b - a),
                )
                hit = cached(folder, key)
                if hit:
                    seg, meta = hit
                else:
                    space(out, round(n * math.prod(target) * 0.5) + 32 * MIB)
                    work = out.parent / code()
                    work.mkdir()
                    seg = work / "shot.h264"
                    encode_part(
                        spec, p, seg, ref, c, source_size, target, session, matrix
                    )
                    metrics = assess(
                        ref, c, p["a"], p["b"], seg, source_size,
                        [] if p["use"] == "scratch" else p["shot"]["areas"],
                    )
                    meta = dict(key=key, sha=digest(seg), metrics=metrics)
                    record(work / "metrics.json", meta)
                    work.rename(safe(folder, key))
                    seg = safe(folder, key, "shot.h264", file=True)
                done[key] = (seg, meta, hit is not None)
                completed += n
            measurements = session.measured
        paths = []
        for p in parts:
            seg, meta, reused = done[p["key"]]
            paths.append((seg, meta["sha"]))
            idx = p["index"]
            summary.append(
                dict(
                    first=p["a"],
                    end=p["b"],
                    index=idx,
                    method=p["use"],
                    filterGraph=repair_graph(p["use"], p["shot"]),
                    reused=reused,
                    **meta,
                )
            )
            warnings.extend(
                dict(shot=idx, **flag) for flag in meta["metrics"]["alerts"]
            )
        report("Joining verified shot boundaries", 75)
        assemble(paths, expected, excerpt, dest)
    measured = clock(["-i", dest], info(["-i", dest]))
    compare_clock(expected, measured)
    sound = audio_digest(dest)
    require(
        sound == (audio_digest(excerpt) if sample else origin["sound"]),
        "The selected performance changed.",
    )
    report("Building the synchronized review", 84)
    controls = []
    if sample and not archive and any(p["method"] != "scale" for p in summary):
        baseline = out.parent / "conventional.mkv"
        ff(
            "-copyts",
            "-i",
            excerpt,
            "-map",
            "0:v:0",
            "-an",
            "-vf",
            f"scale={target[0]}:{target[1]}:flags=lanczos:in_color_matrix={matrix}:out_color_matrix=bt709,"
            + pixel_aspect(c["aspect"], *target),
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "14",
            "-bf",
            "0",
            "-fps_mode",
            "passthrough",
            "-enc_time_base:v",
            f"1:{math.lcm(1000, c['fps'][0])}",
            baseline,
        )
        controls = [("Conventional", baseline)]
    comparison(spec, out, excerpt, dest, report, controls=controls)
    result = dict(
        clock=measured,
        size=list(target),
        method=d["treatment"],
        models=d["models"],
        range=[a, b],
        sound=sound,
        processed=sum(1 for r in summary if not r["reused"]),
        reused=sum(1 for r in summary if r["reused"]),
        warnings=warnings,
        freeMiB=measurements,
        sourceMatrix=matrix,
        control=bool(controls),
    )
    record(out / "picture.json", dict(**result, shots=summary, decisions=d["ranges"]))
    return result
