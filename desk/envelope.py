"""A compact, file-clock amplitude overview. This is a timing guide, never a speech classifier."""

from __future__ import annotations
from fractions import Fraction as F
import subprocess
import math
from .core import require


def write_peaks(reference, clock, target):
    import numpy as np

    # Mono 8 kHz envelope for display. Do not modify or re-sample the soundtrack.
    offset = round(F(*clock["audioStart"]) * 1000)
    block = 40
    expected = math.ceil(clock["audioSamples"] * 200 / clock["audioRate"])
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(reference),
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "8000",
        "-f",
        "s16le",
        "-",
    ]
    cols = 0
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
        try:
            with target.open("xb") as out:
                while raw := p.stdout.read(block * 2 * 2048):
                    data = np.frombuffer(raw, dtype="<i2").astype(np.float32)
                    data = np.pad(data, (0, (-len(data)) % block)).reshape(-1, block)
                    peak = np.max(np.abs(data), axis=1)
                    # Square root for legibility at low levels. Audition the original.
                    mag = np.rint(255 * np.sqrt(peak / 32768)).clip(0, 255).astype("u1")
                    cols += len(mag)
                    require(
                        cols <= expected + 2,
                        "Review the program audio duration before spotting.",
                    )
                    out.write(mag.tobytes())
            require(
                p.wait(timeout=15) == 0 and abs(cols - expected) <= 2,
                "Could not read the selected voice timing.",
            )
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
    return dict(stepMs=5, offsetMs=offset, count=cols)
