"""Reviewed field conform, measured time maps and cut suggestions."""

from __future__ import annotations
from fractions import Fraction as F
import math
from .core import number, one, require

FIELDS = ("progressive", "paired", "bob", "single", "telecine")


def select(d, p, probe):
    method = one(p.get("fields"), FIELDS)
    require(
        method != "progressive" or not probe["interlaced"],
        "Review and select a field treatment first.",
    )
    d["fields"] = method
    d["order"] = (
        one(p.get("order"), ("tff", "bff"))
        if method in ("single", "bob", "telecine")
        else None
    )
    d["phase"] = number(p.get("phase"), 0, 4) if method == "telecine" else None
    if method == "telecine":
        require(
            probe["fps"] in ([30000, 1001], [30, 1]),
            "Use inverse telecine only for a reviewed, continuous 3:2 cycle.",
        )


def rate(f):
    return f"{f.numerator}/{f.denominator}"


def transform(d, src):
    method = d["fields"]
    order = d.get("order")
    n = src["frames"]
    fps = F(*src["fps"])
    recipe = dict(
        kind=method,
        firstFrame=0,
        referenceCount=n,
        inputCount=n,
        outputStride=1,
        sourceStride=1,
        order=order,
    )
    vf = "setfield=prog"
    expected = src.copy()
    if method in ("bob", "single"):
        factor = 2 if method == "bob" else 1
        vf = (
            "bwdif=mode="
            + ("send_field" if method == "bob" else "send_frame")
            + f":parity={order}:deint=all"
        )
        recipe.update(outputStride=factor, referenceCount=n * factor)
        n *= factor
        fps *= factor
    if method == "telecine":
        require(
            n % 5 == 0,
            "The last field cycle is incomplete. Supply a reviewed conform for mixed or partial cycles.",
        )
        drop = d["phase"]
        fps *= F(4, 5)
        n = n * 4 // 5
        lead = F(src["firstPTS"]) * F(*src["timebase"])
        # The fps filter sets frame rate metadata on a zero-based rational grid.
        # Add the measured lead only after that so CFR cannot invent opening frames.
        scale = math.lcm(1000, fps.numerator)
        step = scale * fps.denominator // fps.numerator
        vf = (
            f"fieldmatch=order={order}:combmatch=full,select='not(eq(mod(n,5),{drop}))',"
            f"settb=1/{scale},setpts=N*{step},fps=fps={rate(fps)},"
            f"settb=1/{scale},setpts=N*{step}+{round(lead * scale)}"
        )
        recipe.update(
            sourceStride=5,
            outputStride=4,
            referenceCount=n,
            drop=drop,
            matchedPositions=[j for j in range(5) if j != drop],
        )
    # The encoder clock must represent sub-frame starts as well as whole frames.
    scale = math.lcm(1000, fps.numerator)
    require(scale <= 2147483647, "Supply a standard time base for this conform.")
    opts = ["-enc_time_base:v", f"1:{scale}"]
    expected.update(frames=n, fps=[fps.numerator, fps.denominator])
    return vf, opts, expected, recipe


def scene_cuts(path, clock):
    """Only suggest. Effects and held cels are not editorial boundaries by definition."""
    count = clock["frames"]
    start = F(clock["firstPTS"]) * F(*clock["timebase"])
    fps = F(*clock["fps"])
    import subprocess

    args = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-copyts",
        "-i",
        str(path),
        "-an",
        "-vf",
        "scale=320:-2:flags=area,select='gt(scene,0.31)',metadata=mode=print:key=lavfi.scene_score:file=-",
        "-fps_mode",
        "passthrough",
        "-f",
        "null",
        "-",
    ]
    import re

    cuts = []
    truncated = False
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as p:
        for line in p.stdout:
            m = re.search(rb"pts_time:\s*([.0-9eE+-]+)", line)
            if m:
                frame = round((F(m[1].decode()) - start) * fps)
                if 0 < frame < count and (not cuts or cuts[-1] < frame):
                    if len(cuts) < 1999:
                        cuts.append(frame)
                    else:
                        truncated = True
        require(p.wait() == 0, "Could not analyze scene changes. Check the source.")
    return cuts, truncated


def field_preview(args, out, v):
    from .media import ff

    if not v["interlaced"]:
        return False
    ff(
        *args,
        "-filter_complex",
        "[0:v:0]split=2[x][y];[x]bwdif=mode=send_field:parity=tff,scale=480:-2[top];[y]bwdif=mode=send_field:parity=bff,scale=480:-2[bottom];[top][bottom]hstack=inputs=2[video]",
        "-map",
        "[video]",
        "-an",
        "-t",
        "8",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-threads",
        "3",
        "-preset",
        "veryfast",
        "-movflags",
        "+faststart",
        out / "fields.mp4",
    )
    return True
