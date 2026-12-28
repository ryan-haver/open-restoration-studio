"""Create a verified local derivative from an extracted Studio delivery bundle."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

from desk.core import digest, record, require, require_file, safe, space
from desk.media import clock, compare_clock, decoded_hash, ff, info, probe, run

PROFILES = {
    "preservation": ("picture.mkv", "ffv1", ["-level", "3", "-slicecrc", "1"]),
    "editing": (
        "picture.mov",
        "prores_ks",
        ["-profile:v", "3", "-pix_fmt", "yuv422p10le"],
    ),
    "dnxhr": (
        "picture.mov",
        "dnxhd",
        ["-profile:v", "dnxhr_hq", "-pix_fmt", "yuv422p"],
    ),
    "mxf": ("picture.mxf", "dnxhd", ["-profile:v", "dnxhr_hq", "-pix_fmt", "yuv422p"]),
    "screening": (
        "picture.mp4",
        "libx264",
        ["-crf", "15", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
    ),
    "frames": ("frame-%08d.png", "png", ["-pix_fmt", "rgb24", "-start_number", "0"]),
}


def load(folder, expected):
    manifest = safe(folder, "manifest.json", file=True)
    require_file(manifest, expected)
    data = json.loads(manifest.read_bytes())
    files = data["files"]
    require(
        data.get("format") == "restoration-studio-delivery-v1"
        and "master.mkv" in files
        and set(files) <= {"master.mkv", "english.srt", "english.ass"},
        "Select an extracted Studio release package.",
    )
    for name, item in files.items():
        path = safe(folder, name, file=True)
        require_file(path, item["sha256"])
        require(path.stat().st_size == item["bytes"], "Unexpected delivery file size.")
    return data


def frame_hash(args, pixel):
    return ff(
        *args,
        "-map",
        "0:v:0",
        "-pix_fmt",
        pixel,
        "-c:v",
        "rawvideo",
        "-fps_mode",
        "passthrough",
        "-f",
        "hash",
        "-hash",
        "sha256",
        "-",
    ).strip()


def export(folder, expected, dest, profile):
    data = load(folder, expected)
    name, encoder, options = PROFILES[profile]
    require(
        not dest.exists() and not dest.is_symlink() and dest.parent.is_dir(),
        "Choose a new output folder under an existing parent.",
    )
    args = [
        "-protocol_whitelist",
        "file,pipe",
        "-f",
        "matroska",
        "-i",
        folder / "master.mkv",
    ]
    meta = info(args)
    # The DNxHR encoder loses non-square sample geometry in PAL MXF.
    # Intra MPEG-2 retains the native SD raster and a display aspect flag.
    if (
        profile == "mxf"
        and meta["size"] == [720, 576]
        and meta["fps"] == [25, 1]
        and meta["sar"] != [1, 1]
    ):
        encoder = "mpeg2video"
        options = ["-b:v", "50M", "-g", "1", "-pix_fmt", "yuv422p"]
    streams = probe(args, "-show_streams")["streams"]
    pictures = [s for s in streams if s["codec_type"] == "video"]
    subs = [s for s in streams if s["codec_type"] == "subtitle"]
    tracks = meta["tracks"]
    # The ASS sidecar is always optional inside the MKV. A styled release
    # embeds it after SRT. No unmapped, duplicated or missing SRT streams.
    embedded = ["subrip"] if "english.srt" in data["files"] else []
    allowed = [embedded]
    if embedded and "english.ass" in data["files"]:
        allowed.append(["subrip", "ass"])
    require(
        len(pictures) == 1
        and len(streams) == 1 + len(tracks) + len(subs)
        and [s["codec_name"] for s in subs] in allowed
        and ("english.ass" not in data["files"] or "english.srt" in data["files"]),
        "Unmapped stream. Inspect the release before conversion.",
    )
    codecs = (
        run(["ffmpeg", "-hide_banner", "-encoders"], timeout=10)
        .decode(errors="replace")
        .split()
    )
    sound = "alac" if profile == "screening" else "pcm_s24le"
    require(
        encoder in codecs and sound in codecs, "The selected encoders are unavailable."
    )
    source = clock(args, meta)
    require(
        source["frames"] == data["frames"]
        and source["fps"] == data["fps"]
        and source["audioRate"] == data["sampleRate"]
        and source["audioSamples"] == data["originalSamples"],
        "The delivery clock does not match its receipt.",
    )
    if profile == "mxf":
        require(
            all(s["channels"] <= 2 for s in tracks) and source["audioRate"] == 48000,
            "Use 48 kHz mono or stereo for this MXF profile.",
        )
    width, height = meta["size"]
    space(
        dest.parent,
        width * height * source["frames"] * 6
        + sum(s["channels"] * source["audioSamples"] * 8 for s in tracks),
    )
    sequence = profile == "frames"
    with tempfile.TemporaryDirectory(prefix=".studio-export-", dir=dest.parent) as tmp:
        out = Path(tmp) / "output"
        out.mkdir()
        ff(
            "-copyts",
            *args,
            "-map",
            "0:v:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-c:v",
            encoder,
            "-threads:v",
            "4",
            "-fps_mode",
            "passthrough",
            *options,
            *([] if sequence else ["-map", "0:a", "-c:a", sound]),
            out / name,
        )
        if sequence:
            fps = "/".join(map(str, source["fps"]))
            target = ["-framerate", fps, "-start_number", "0", "-i", out / name]
            require(
                sum(1 for _ in out.glob("frame-*.png")) == source["frames"]
                and frame_hash(args, "rgb24") == frame_hash(target, "rgb24"),
                "PNG readback changed frames.",
            )
        else:
            target = ["-i", out / name]
            result = info(target)
            require(
                result["size"] == meta["size"] and len(result["tracks"]) == len(tracks),
                "Unexpected exported dimensions or tracks.",
            )
            compare_clock(source, clock(target, result))
            if profile == "preservation":
                pixel = pictures[0]["pix_fmt"]
                require(
                    frame_hash(args, pixel) == frame_hash(target, pixel),
                    "FFV1 readback changed pixels.",
                )
        audio = []
        for i, track in enumerate(tracks):
            timing = source if not i else clock(args, info(args, i), audio=i)
            pcm = decoded_hash(args, i)
            wave = out / f"track-{i + 1:02}.wav"
            offset = timing["audioStart"]
            samples = round(offset[0] * timing["audioRate"] / offset[1])
            require(samples >= 0, "Negative audio origin is unsupported for BWF.")
            ff(
                *args,
                "-map",
                f"0:a:{i}",
                "-map_metadata",
                "-1",
                "-c:a",
                "pcm_s24le",
                "-rf64",
                "auto",
                "-write_bext",
                "1",
                "-metadata",
                f"time_reference={samples}",
                wave,
            )
            require(
                decoded_hash(["-i", wave], 0) == pcm, "BWF audio differs on readback."
            )
            if not sequence:
                if i:
                    compare_clock(timing, clock(target, info(target, i), audio=i))
                require(
                    result["tracks"][i]["channels"] == track["channels"]
                    and decoded_hash(target, i) == pcm,
                    "Export changed channel count or decoded audio.",
                )
            audio.append(
                dict(
                    **track,
                    sampleRate=timing["audioRate"],
                    start=offset,
                    samples=timing["audioSamples"],
                    pcm24=pcm,
                    bwf=wave.name,
                )
            )
        for sidecar in data["files"]:
            if sidecar != "master.mkv":
                shutil.copyfile(folder / sidecar, out / sidecar)
                require_file(out / sidecar, data["files"][sidecar]["sha256"])
        load(folder, expected)
        receipt = dict(
            profile=profile,
            inputManifest=expected,
            video=name,
            encoder=encoder,
            encoderOptions=options,
            raster=meta["size"],
            displayAspect=meta["aspect"],
            clock=source,
            audio=audio,
            captions="separate sidecars",
            approved=False,
            files={p.name: digest(p) for p in sorted(out.iterdir())},
        )
        record(out / "conversion.json", receipt)
        require(not dest.exists(), "Output already exists.")
        out.rename(dest)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    p = parser.parse_args()
    export(p.folder, p.manifest_sha256, p.dest, p.profile)
    print("Verified derivative. Review before delivery.")


if __name__ == "__main__":
    main()
