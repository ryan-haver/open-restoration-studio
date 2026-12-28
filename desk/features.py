"""Inspect local media tools before accepting a program. No provider imports or downloads."""

from __future__ import annotations

import subprocess
import sys
from .core import Problem, require

MANDATORY = {
    "-encoders": {
        "libx264",
        "ffv1",
        "flac",
        "aac",
        "pcm_s16le",
        "pcm_s24le",
        "png",
        "rawvideo",
    },
    # Include intermediate file formats and the readback path. A build capable
    # of producing a picture must also be able to inspect and verify it.
    "-muxers": {
        "image2pipe",
        "rawvideo",
        "h264",
        "s16le",
        "flac",
        "wav",
        "matroska",
        "mp4",
        "srt",
        "ass",
        "null",
        "hash",
        "framehash",
    },
    "-filters": {
        "scale",
        "setsar",
        "format",
        "settb",
        "setpts",
        "xstack",
        "bwdif",
        "fieldmatch",
        "aresample",
        "atrim",
        "adelay",
        "apad",
        "fps",
        "trim",
        "setfield",
        "select",
        "metadata",
        "split",
        "hstack",
        "blend",
        "maskedmerge",
        "unsharp",
        "hqdn3d",
        "asetpts",
        "aformat",
        "ebur128",
    },
    "-bsfs": {"setts"},
}


def query(tool, flag):
    try:
        p = subprocess.run(
            [tool, "-hide_banner", flag],
            check=True,
            timeout=8,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise Problem(f"Check the local {tool} executable and path.") from exc
    return p.stdout.decode(errors="replace")


def names(text, flag):
    pos = 0 if flag == "-bsfs" else 1
    return {v[pos] for line in text.splitlines() if len(v := line.split()) > pos}


def inspect(listing=query):
    versions = {}
    dvd = True
    for tool in ("ffmpeg", "ffprobe"):
        version = listing(tool, "-version").split()
        require(
            len(version) > 2 and version[:2] == [tool, "version"],
            f"Install {tool} and verify the path.",
        )
        versions[tool] = version[2][:64]
        demux = names(listing(tool, "-demuxers"), "-demuxers")
        dvd = dvd and "dvdvideo" in demux
        require(
            any("matroska" in name.split(",") for name in demux),
            f"This {tool} has no Matroska demuxer.",
        )
    missing = []
    optional = []
    voice = []
    tools = {}
    for flag, required in MANDATORY.items():
        present = names(listing("ffmpeg", flag), flag)
        tools[flag] = present
        if flag == "-filters":
            from .treatments import REPAIRS
            voice = sorted({"equalizer", "acompressor", "deesser", "afftdn"} & present)
            optional = [key for key, expr in REPAIRS.items() if expr.split("=")[0] in present]
        missing.extend(sorted(required - present))
    require(
        not missing, "Install a full FFmpeg build. Missing " + ", ".join(missing) + "."
    )
    formats = {
        "screening": ("alac", "mp4"),
        "editing": ("prores_ks", "mov"),
        "dnxhr": ("dnxhd", "mov"),
        "mxf": ("dnxhd", "mxf"),
        "pal_mxf": ("mpeg2video", "mxf"),
        "preservation": ("ffv1", "matroska"),
        "frames": ("png", "image2"),
    }
    unavailable = {}
    for profile, (encoder, container) in formats.items():
        needs = []
        if encoder not in tools["-encoders"]:
            needs.append(encoder + " encoder")
        if container not in tools["-muxers"]:
            needs.append(container + " muxer")
        if needs:
            unavailable[profile] = ", ".join(needs)
    return dict(**versions, dvd=dvd, python=sys.version.split()[0], manual=True,
                repairs=optional, voiceFilters=voice, unavailableFormats=unavailable)


if __name__ == "__main__":
    import json

    print(json.dumps(inspect()))
