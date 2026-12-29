"""Proof of detail at source scale. Flags are leads for a person, never a pass on artwork."""

from __future__ import annotations

from contextlib import contextmanager
from fractions import Fraction as F
import subprocess
from .core import require
from .media import ff


LIMITS = {
    "fine lines": 0.24,
    "sparse line loss": 0.65,
    "image change": 0.055,
    "protected detail": 0.033,
    "new black frame": 1,
    "possible freeze": 1,
    "new clipped levels": 0.04,
    "luma jump": 12 / 255,
    "single-frame flash": 10 / 255,
    "new combing": 0.008,
}


def comb_runs(frame):
    """Locate alternating scanline excursions. Isolated ink lines do not count."""
    middle = frame[1:-1, ::4]
    above = middle - frame[:-2, ::4]
    below = middle - frame[2:, ::4]
    peaks = ((above > 24) & (below > 24)) | ((above < -24) & (below < -24))
    return peaks[:-2] & peaks[1:-1] & peaks[2:]


def seconds(t):
    return f"{float(t):.9f}"


def position(clock, i):
    return F(clock["firstPTS"]) * F(*clock["timebase"]) + F(i, 1) / F(*clock["fps"])


def seek(path, clock, index):
    # The working reference is intra-only. Seek just before the requested
    # centre time, relative to the stream's absolute origin, then trim by PTS.
    t = max(F(0), position(clock, index) - F(1, 4) / F(*clock["fps"]))
    start = seconds(max(F(0), t - 2))
    return [
        "-copyts",
        "-seek_timestamp",
        "1",
        "-ss",
        start,
        "-i",
        path,
    ], f"trim=start={seconds(t)},setpts=PTS-STARTPTS"


def still(path, clock, index):
    args, trim = seek(path, clock, index)
    data = ff(
        *args,
        "-an",
        "-map",
        "0:v:0",
        "-vf",
        trim,
        "-frames:v",
        "1",
        "-pix_fmt",
        "rgb24",
        "-c:v",
        "png",
        "-f",
        "image2pipe",
        "-",
        timeout=18,
    )
    require(
        data.startswith(b"\x89PNG"),
        "This frame is unavailable. Check the selected version.",
    )
    return data


@contextmanager
def decoding(args, count, size, fmt):
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-nostdin",
        "-threads",
        "3",
        "-filter_threads",
        "3",
        *args,
        "-an",
        "-sn",
        "-frames:v",
        count,
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        fmt,
        "-threads",
        "3",
        "-f",
        "rawvideo",
        "-",
    ]
    proc = subprocess.Popen(
        list(map(str, cmd)), stdout=subprocess.PIPE, stdin=subprocess.DEVNULL
    )

    def frames():
        for _ in range(count):
            data = proc.stdout.read(size)
            require(
                len(data) == size,
                "The requested frames are incomplete. Recheck the cut.",
            )
            yield data

    try:
        yield frames()
        require(
            not proc.stdout.read(1) and proc.wait(timeout=60) == 0,
            "Frame decoding failed.",
        )
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.wait(timeout=10)


def seam_alerts(ref, source_clock, dest, output_clock, start, source_size, parts):
    """Read the assembled movie so cached and fresh parts share the same QC."""
    from itertools import pairwise

    for left, right in pairwise(parts):
        if left["index"] != right["index"]:
            continue
        cut = right["a"]
        require(left["b"] == cut, "Missing frames at a processing boundary.")
        result = assess(ref, source_clock, max(left["a"], cut - 2),
                        min(right["b"], cut + 2), dest, source_size, [],
                        joined=(output_clock, start))
        for flag in result["alerts"]:
            if flag["kind"] in ("single-frame flash", "possible freeze", "luma jump"):
                yield dict(shot=left["index"], **flag)


def assess(ref, clock, a, b, seg, source_size, areas, *, joined=None):
    """Find small, local contrast losses that a full-frame average can hide."""
    from .regions import at, silhouette
    import numpy as np

    w, h = source_size
    require(w * h <= 8_500_000, "Use a source analysis raster up to UHD.")
    src, trim = seek(ref, clock, a)
    src += ["-vf", trim + ",format=gray"]
    resize = f"scale={w}:{h}:flags=area,format=gray"
    if joined is not None:
        output_clock, start = joined
        scaled, trim_out = seek(seg, output_clock, a - start)
        scaled += ["-vf", trim_out + "," + resize]
    else:
        rate = F(*clock["fps"])
        scaled = ["-framerate", str(rate), "-f", "h264", "-i", seg, "-vf", resize]
    count = b - a
    tile = min(32, w, h)
    sx = tile * (w // tile)
    sy = tile * (h // tile)

    def stats(frame):
        # Local luma changes in both directions. Include the last row and column
        # by sampling overlapping edge tiles when the raster is not divisible.
        g = np.abs(np.diff(frame, axis=0, append=frame[-1:])) + np.abs(
            np.diff(frame, axis=1, append=frame[:, -1:])
        )
        if w % tile:
            g = np.concatenate((g[:, :sx], g[:, -tile:]), axis=1)
        if h % tile:
            g = np.concatenate((g[:sy, :], g[-tile:, :]), axis=0)
        return g.reshape(g.shape[0] // tile, tile, -1, tile).mean(axis=(1, 3))

    worst = {}
    scanned = 0
    previous = None
    previous_offset = None
    last_step = None
    held = 0

    def flag(tag, risk, frame, x, y, width, height, kind):
        if risk <= 0 or (tag in worst and risk <= worst[tag]["score"]):
            return
        worst[tag] = dict(
            frame=frame,
            x=int(x),
            y=int(y),
            w=width,
            h=height,
            score=float(risk),
            threshold=LIMITS[kind],
            kind=kind,
        )

    with (
        decoding(src, count, w * h, "gray") as before,
        decoding(scaled, count, w * h, "gray") as after,
    ):
        for i, (left, right) in enumerate(zip(before, after, strict=True), a):
            x = np.frombuffer(left, "u1").reshape(h, w).astype(np.int16)
            y = np.frombuffer(right, "u1").reshape(h, w).astype(np.int16)
            xg = stats(x)
            yg = stats(y)
            risk = np.where(xg > 10, (xg - yg) / (xg + 0.01), 0)
            v, u = np.unravel_index(np.argmax(risk), risk.shape)
            flag(
                "line",
                risk[v, u],
                i,
                min(u * tile, w - tile),
                min(v * tile, h - tile),
                tile,
                tile,
                "fine lines",
            )
            # A thin feature in a flat tile can disappear below the dense-line
            # gate. Require a much greater *relative* loss on these tiles.
            sparse = np.where((xg >= 3) & (xg <= 10), (xg - yg) / (xg + 0.01), 0)
            row, col = np.unravel_index(np.argmax(sparse), sparse.shape)
            flag(
                "sparse", sparse[row, col], i, min(col * tile, w - tile),
                min(row * tile, h - tile), tile, tile, "sparse line loss",
            )
            if h >= 5:
                comb = comb_runs(y) & ~comb_runs(x)
                score = float(comb.mean())
                if score >= LIMITS["new combing"]:
                    rows = np.flatnonzero(comb.any(axis=1))
                    cols = np.flatnonzero(comb.any(axis=0))
                    x0, y0 = int(cols[0]) * 4, int(rows[0])
                    x1, y1 = min(w, (int(cols[-1]) + 1) * 4), int(rows[-1]) + 5
                    flag("comb", score, i, x0, y0, x1 - x0, y1 - y0, "new combing")
            delta = np.abs(x - y)
            flag("frame", float(delta.mean()) / 255, i, 0, 0, w, h, "image change")
            # Downsample only temporal diagnostics. Compare against source motion
            # to avoid treating an intentional held drawing as a render freeze.
            src_grid = x[::4, ::4].copy()
            out_grid = y[::4, ::4].copy()
            offset = float(out_grid.mean() - src_grid.mean())
            if out_grid.max() < 12 and src_grid.mean() > 32:
                flag("black", 1, i, 0, 0, w, h, "new black frame")
            clipped = ((out_grid >= 254) & (src_grid < 241)) | (
                (out_grid <= 1) & (src_grid > 14)
            )
            if clipped.mean() >= 0.04:
                flag("levels", clipped.mean(), i, 0, 0, w, h, "new clipped levels")
            if previous is not None:
                source_motion = float(np.abs(src_grid - previous[0]).mean())
                render_motion = float(np.abs(out_grid - previous[1]).mean())
                held = held + 1 if render_motion < 0.6 and source_motion > 4 else 0
                if held >= 2:
                    flag("hold", 1, i-1, 0, 0, w, h, "possible freeze")
                if source_motion < 5 and abs(offset-previous_offset) >= 12:
                    flag("pulse", abs(offset-previous_offset)/255, i, 0, 0, w, h, "luma jump")
                # Look for an isolated residual spike on a stable source.
                # A matching source flash, cut or monotonic fade must not count.
                step = offset - previous_offset
                if source_motion < 5 and last_step is not None and abs(step + last_step) <= 4:
                    if step * last_step < 0:
                        flag(
                            "flash", min(abs(step), abs(last_step)) / 255,
                            i - 1, 0, 0, w, h, "single-frame flash",
                        )
                last_step = step if source_motion < 5 else None
            previous = src_grid, out_grid
            previous_offset = offset
            for j, region in enumerate(areas):
                r = at(region, i)
                x0, y0 = r["x"], r["y"]
                rw, rh = r["w"], r["h"]
                err = delta[y0 : y0 + rh, x0 : x0 + rw]
                if region.get("polygon") or region.get("ellipse"):
                    inside = np.asarray(silhouette(r if "polygon" in r else region, rw, rh)) > 0
                    err = err[inside]
                flag(j, float(err.mean()) / 255, i, x0, y0, rw, rh, "protected detail")
            scanned += 1
    require(scanned == count, "Incomplete detail check.")
    flags = [v for v in worst.values() if v["score"] >= v["threshold"]]
    return dict(
        scanned=scanned, thresholds=LIMITS, worst=list(worst.values()), alerts=flags
    )
