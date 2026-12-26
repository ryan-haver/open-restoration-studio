"""Helpers for read-only catalog imports."""

import array
import hashlib
import math
import subprocess
import sys


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*cmd):
    return subprocess.check_output(list(map(str, cmd)), stdin=subprocess.DEVNULL)


def ensure(ok, reason):
    if not ok:
        raise ValueError(reason)


def peaks(file, duration):
    # Include start silence in the waveform display only.
    pcm = array.array(
        "h",
        run(
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-copyts",
            "-i",
            file,
            "-map",
            "0:a:0",
            "-vn",
            "-af",
            "aresample=8000:async=1:first_pts=0",
            "-ac",
            1,
            "-f",
            "s16le",
            "-",
        ),
    )
    target = duration * 8
    del pcm[target:]
    if len(pcm) < target:
        pcm.extend(array.array("h", [0]) * (target - len(pcm)))
    if sys.byteorder != "little":
        pcm.byteswap()
    # 40 ms bins in excerpts, approximately 250 ms bins for a full title.
    n = max(320, math.ceil(len(pcm) / 6400))
    values = [
        max(abs(max(part)), abs(min(part)))
        for i in range(0, len(pcm), n)
        for part in (pcm[i : i + n],)
    ]
    scale = max(1, max(values))
    return [round(100 * math.sqrt(v / scale)) for v in values]
