"""Numbered picture and audio fixtures, re-edit boundaries and local spatial proof."""

from __future__ import annotations
import argparse
import asyncio
from fractions import Fraction as F
import subprocess
from pathlib import Path
import time

from PIL import Image, ImageDraw
from desk_proofs import until, rejects
from desk_regression import accept, media, change, checked
from desk.core import Problem, code, digest, read, record, ownership
from desk.detail import still
from desk.media import info
from desk.providers import configured
from desk.runner import Runner
from desk.store import Store


def numbered(path, n=200, fps=F(25), treatment="progressive"):
    audio = round(n / fps * 48000)
    vf = ["setsar=1"]
    codec = ["-c:v", "ffv1"]
    if treatment in ("bob", "single"):
        vf += ["setfield=tff"]
        codec = ["-c:v", "mpeg2video", "-q:v", "2", "-flags", "+ilme+ildct"]
    if treatment == "telecine":
        vf += ["telecine=first_field=top:pattern=23"]
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-n",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        "320x240",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=650:r=48000:d={float(n / fps) + 1}",
        "-vf",
        ",".join(vf),
        *codec,
        "-threads",
        "2",
        "-pix_fmt",
        "yuv420p",
        "-af",
        f"atrim=end_sample={audio}",
        "-c:a",
        "pcm_s16le",
        path,
    ]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            img = Image.new(
                "RGB", (320, 240), ["#1e2b44", "#dfdcbe", "#516c55"][min(2, i * 3 // n)]
            )
            dr = ImageDraw.Draw(img)
            for j in range(9):
                dr.rectangle(
                    [3 + 32 * j, 2, 32 * j + 31, 30],
                    fill="white" if i & (1 << j) else "black",
                )
            x = 20 + 2 * (i % 100)
            dr.ellipse((x, 82, x + 30, 112), fill="#efbf80", outline="black", width=2)
            dr.ellipse((x + 6, 92, x + 10, 96), fill="black")
            dr.ellipse((x + 20, 92, x + 24, 96), fill="black")
            dr.line((x + 12, 104, x + 17, 104), fill="black")
            dr.text((21, 200), f"Frame {i}", fill="white")
            p.stdin.write(img.tobytes())
        p.stdin.close()
        assert p.wait(timeout=25) == 0
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


def numbers(path, y=0):
    frames = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-vf",
            f"scale=320:240,crop=320:32:0:{y}",
            "-map",
            "0:v:0",
            "-pix_fmt",
            "gray",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return [
        sum((1 << j) for j in range(9) if frames[base + 16 * 320 + 16 + 32 * j] > 127)
        for base in range(0, len(frames), 10240)
    ]


def shot(a, b, method="default", areas=None, **extra):
    return dict(first=a, end=b, use=method, areas=areas or [], **extra)


region = {"x": 20, "y": 80, "w": 238, "h": 35, "label": "Eye line"}


async def exercise(root, cfg, name):
    root.mkdir()
    st = Store(root, cfg)
    q = Runner(st, {"providers": cfg})
    q.start()
    try:
        path = root / "assets" / "source.mkv"
        n, fps, field = 200, F(25), "progressive"
        if name == "film":
            n, fps = 144, F(24000, 1001)
        if name in ("bob", "single"):
            n, field = 60, name
        if name == "telecine":
            n, fps, field = 72, F(24000, 1001), name
        ai = name in ("neural", "neural6", "cancel")
        if ai:
            n = 36
        if name == "portrait":
            n = 16
        numbered(path, n, fps, field)
        e = media(st, path, mode="assisted" if ai else "manual")
        e = await checked(st, q, e, "probe")
        e = change(
            st,
            e,
            "confirm",
            confirmed=True,
            fields=field,
            order="tff",
            phase=2,
            tail=True,
        )
        e = await checked(st, q, e, "conform")
        origin = st.results(e)["conform"]
        c = origin["clock"]
        ref = root / "editions" / e["versions"]["conform"] / "reference.mkv"
        expected = n * 2 if field == "bob" else n
        assert c["frames"] == expected and F(*c["fps"]) == fps * (
            2 if field == "bob" else 1
        ), (c, n)
        assert c["audioSamples"] == round(n / fps * 48000)
        assert (
            len((ref.parent / "source.pts").read_text().splitlines())
            == origin["source"]["frames"]
        )
        assert len((ref.parent / "reference.pts").read_text().splitlines()) == expected
        ids = numbers(ref)
        if field == "telecine":
            assert ids == list(range(n)), (ids[:24], n)
        else:
            assert ids == [i // (2 if field == "bob" else 1) for i in range(expected)]
        assert still(ref, c, expected - 1)
        rejects(
            Problem, change, st, e, "recipe", treatment="animevideo", size=720
        ) if not ai else None
        rejects(Problem, st.enqueue, e["id"], e["rev"], "render")
        step = expected // 3
        cases = [
            shot(0, step),
            shot(step, step * 2, "default", [region]),
            shot(step * 2, expected),
        ]
        rejects(Problem, change, st, e, "shots", ranges=[shot(1, expected)])
        e = change(st, e, "shots", ranges=cases)
        mode = "anime6b" if name == "neural6" else "animevideo" if ai else "scale"
        e = change(
            st,
            e,
            "recipe",
            size=720 if ai else 2160 if name == "portrait" else 0,
            treatment=mode,
            sampleStart=min(23, expected - 1),
            sampleLength=5,
            strength=35,
        )
        t0 = time.monotonic()
        if name == "cancel":
            j = st.enqueue(e["id"], e["rev"], "sample")
            q.notify()
            import psutil

            def has_adapter():
                if not q.tree or not q.tree.pid:
                    return False
                try:
                    return any(
                        any("neural.py" in s for s in p.cmdline())
                        for p in psutil.Process(q.tree.pid).children(recursive=True)
                    )
                except psutil.Error:
                    return False

            await until(has_adapter)
            st.cancel(j)
            await until(lambda: st.job(j)["state"] == "cancelled")
            assert (
                q.tree is None
                and not q.fault
                and "sample" not in st.get(e["id"])["versions"]
            )
            with ownership(Path(cfg["animevideo"]["device"]), "gpu.lock"):
                pass
            return dict(cancelled=True, releasedGPU=True)
        e = await checked(st, q, e, "sample")
        sample = st.results(e)["sample"]
        a, b = sample["range"]
        assert (
            numbers(root / "editions" / e["versions"]["sample"] / "picture.mkv")
            == ids[a:b]
        )
        assert sample["processed"] > 0
        e = accept(st, e, "sample")
        e = await checked(st, q, e, "render")
        result = st.results(e)["render"]
        picture = root / "editions" / e["versions"]["render"] / "picture.mkv"
        assert numbers(picture) == ids
        assert result["sound"] == origin["sound"]
        first = read(picture.parent / "picture.json")["shots"]
        assert (
            sum(r["metrics"]["scanned"] for r in first) == expected and len(first) == 3
        )
        assert info(["-i", picture])["aspect"] == [4, 3]
        if name == "portrait":
            assert result["size"] == [2880, 2160]
        rec = dict(
            clock=c["fps"],
            map=origin["map"],
            verifiedFrameIds=expected,
            selectedRange=[a, b],
            suggested=origin["suggested"],
            sound=result["sound"],
            size=result["size"],
            flags=len(result["warnings"]),
            method=mode,
            freeMiB=sample["freeMiB"],
            seconds=round(time.monotonic() - t0, 3),
        )
        if name == "normal":
            assert len(origin["suggested"]) >= 2
            # Replace just the middle shot with a reviewed external edit.
            revised = root / "assets" / "artist.mkv"
            await asyncio.to_thread(
                subprocess.run,
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-n",
                    "-i",
                    ref,
                    "-vf",
                    f"trim=start_frame={step}:end_frame={step * 2},setpts=PTS-STARTPTS,eq=contrast=1.02",
                    "-an",
                    "-c:v",
                    "ffv1",
                    revised,
                ],
                check=True,
            )
            rid = code()
            e = st.asset(
                e["id"],
                e["rev"],
                dict(
                    role="correction",
                    id=rid,
                    episode=e["id"],
                    file=revised.name,
                    sha=digest(revised),
                    size=revised.stat().st_size,
                    name=revised.name,
                ),
            )
            cases[1] = shot(
                step,
                step * 2,
                "artist",
                [region],
                replacement=rid,
                provenance="Local test correction",
                checked=True,
            )
            e = change(st, e, "shots", ranges=cases)
            assert "render" not in e["versions"] and not e["signatures"]
            e = await checked(st, q, e, "sample")
            e = accept(st, e, "sample")
            e = await checked(st, q, e, "render")
            updated = root / "editions" / e["versions"]["render"] / "picture.mkv"
            final = read(updated.parent / "picture.json")["shots"]
            assert numbers(updated) == ids and numbers(picture) == ids
            assert [
                one["sha"] == two["sha"] for one, two in zip(first, final, strict=True)
            ] == [
                True,
                False,
                True,
            ]
            assert final[0]["reused"] and final[2]["reused"]
            rec["revision"] = "Two unchanged neighbors reused byte for byte"
            e = change(st, e, "shots", ranges=[shot(0, expected)])
            e = change(st, e, "recipe", size=0, treatment="archive")
            e = await checked(st, q, e, "sample")
            e = accept(st, e, "sample")
            e = await checked(st, q, e, "render")
            archive = root / "editions" / e["versions"]["render"] / "picture.mkv"
            assert (
                numbers(archive) == ids
                and info(["-i", archive])["videoCodec"] == "ffv1"
            )
            rec["archive"] = "FFV1 reference stream copy"
        if ai:
            assert sample["control"] and sample["freeMiB"][mode] > 4608
            e = change(st, e, "mode", mode="manual")
            assert (
                not e["draft"]["models"]
                and "render" not in e["versions"]
                and "sample" not in e["versions"]
            )
            rec["manualSwitchClearsNeural"] = True
        return rec
    finally:
        await q.close()
        st.close()


async def main(args):
    root = args.out.resolve()
    root.mkdir(parents=True)
    cfg = configured(args.providers)
    results = {}
    for case in args.cases:
        assert case not in results
        print("Starting", case, flush=True)
        results[case] = await exercise(root / case, cfg, case)
        print(case, "passed", str(results[case])[:72], flush=True)
        record(root / "passed.json", results)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--providers", type=Path)
    p.add_argument(
        "--cases",
        nargs="+",
        default=["normal", "film", "bob", "single", "telecine", "portrait"],
        choices=[
            "normal",
            "film",
            "bob",
            "single",
            "telecine",
            "portrait",
            "neural",
            "neural6",
            "cancel",
        ],
    )
    asyncio.run(main(p.parse_args()))
