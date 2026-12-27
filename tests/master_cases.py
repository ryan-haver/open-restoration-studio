"""Build independent delivery variants and read every stream back after mux."""

from __future__ import annotations
import argparse
import asyncio
import subprocess
from pathlib import Path
from desk import master
from desk.core import Problem, digest, record
from desk.runner import Runner
from desk.store import Store
from desk.media import ff
from desk_proofs import rejects
from dialogue_cases import start, english, perform, finish_mix
from desk_regression import change


def capture(path, stream, encoding="s24le"):
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-nostdin",
            "-copyts",
            "-i",
            path,
            "-map",
            stream,
            *(["-fps_mode", "passthrough"] if encoding == "rawvideo" else []),
            "-f",
            encoding,
            "pipe:1",
        ]
    )


def read_all(st, e, folder, r):
    dest = folder / "master.mkv"
    origin = st.root / "editions" / e["versions"]["render"] / "picture.mkv"
    assert r["masterSha256"] == digest(dest) and r["masterBytes"] == dest.stat().st_size
    assert capture(dest, "0:v:0", "rawvideo") == capture(origin, "0:v:0", "rawvideo")
    assert capture(dest, "0:a:0") == capture(st.root / "assets" / "first.mkv", "0:a:0")
    if r["dub"]:
        assert capture(dest, "0:a:1") == capture(
            st.root / "editions" / e["versions"]["mix"] / "english-mix.wav", "0:a:0"
        )
        assert len(capture(dest, "0:a:1")) == r["dub"]["samples"] * 6
    assert r["clock"]["lead"] == 200 and r["video"]["seekFrames"] == [0, 112, 224]
    assert r["originalLanguage"] == "yue"


async def exercise(base):
    base.mkdir(parents=True)
    st = Store(base)
    q = Runner(st)
    q.start()
    proof = {}
    try:
        e = await start(st, q, "manual")
        e = await english(st, q, e, proof)
        e = await perform(st, q, e, proof, False)
        e = await finish_mix(st, q, e, proof)
        for target in ("picture", "english", "dub"):
            d = e["draft"]
            d.update(goal=target, audioTag="yue", styled=target == "dub")
            output = base / ("deliver-" + target)
            output.mkdir()
            data = st.results(e)
            spec = dict(
                episode=e,
                root=str(base),
                results=data,
                asset=st.data("assets", d["source"]),
            )
            r = master.mux(spec, output, lambda *a: None)
            read_all(st, e, output, r)
            assert len(r["tracks"]) == dict(picture=2, english=3, dub=5)[target]
            proof[target] = r
            print(target, r["video"], r["dub"], flush=True)
        stale = change(st, e, "levels", bedGain=-4, dialogueGain=-2)
        stale["draft"]["goal"] = "dub"
        rejects(Problem, master.verify_plan, stale, st.results(stale))
        proof["staleMixStopped"] = True
        # Corruption in the output is detected even with the correct file name.
        damaged = base / "bad.mkv"
        good = base / "deliver-dub" / "master.mkv"
        ff(
            "-i",
            good,
            "-map",
            "0",
            "-vf",
            "hflip",
            "-c",
            "copy",
            "-c:v",
            "ffv1",
            damaged,
        )
        rejects(
            Problem,
            master.verify_video,
            data["render"],
            base / "editions" / e["versions"]["render"] / "picture.mkv",
            damaged,
            r["clock"],
            d,
            lambda *a: None,
        )
        proof["substitutedVideoStopped"] = True
        record(base / "passed.json", proof)
    finally:
        await q.close()
        st.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    asyncio.run(exercise(p.parse_args().out.resolve()))
