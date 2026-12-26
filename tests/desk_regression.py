"""Regression cases from the first non-author milestone review."""

from __future__ import annotations
import argparse
import asyncio
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from desk_proofs import attach, rejects, until
from desk.core import Problem, code, digest, record
from desk.media import info
from desk.store import Store, validate_cues
from desk.runner import Runner, Tree
from desk.http import board, RUNNER
from aiohttp.test_utils import TestClient, TestServer


async def failed_stop(root):
    st = Store(root)
    ep = attach(st)
    q = Runner(st)
    try:
        q.start()
        with patch.object(
            Tree, "empty", side_effect=OSError("simulated ownership query failure")
        ):
            j = st.enqueue(ep["id"], ep["rev"], "probe")
            q.notify()
            await until(lambda: q.tree and q.tree.pid)
            st.cancel(j)
            await until(lambda: q.task.done())
        assert q.fault and st.paused()
        job = st.job(j)
        assert job["state"] == "interrupted" and job["detail"] == q.fault
    finally:
        await q.close()
        st.close()
    app = board(root, root / "inbox", ["127.0.0.1"])
    async with TestClient(TestServer(app)) as client:
        page = await client.get("/v1/desk")
        origin = str(client.make_url("/")).rstrip("/")
        key = (await page.json())["guard"]
        app[RUNNER].fault = "Worker fault"
        for action in ("resume", "retry"):
            r = await client.post(
                "/v1/queue",
                json={"action": action, "id": j},
                headers={"Origin": origin, "X-Desk-Key": key},
            )
            assert r.status == 422
    st = Store(root)
    assert (
        st.paused()
        and st.job(j)["detail"] == q.fault
        and st.job(j)["state"] == "interrupted"
    )
    assert st.hold() == j
    rejects(Problem, st.pause, False)
    rejects(Problem, st.retry, j)
    rejects(Problem, st.acknowledge, j, False)
    st.acknowledge(j, True)
    assert st.paused() and not st.hold()
    st.pause(False)
    st.close()


async def checked(st, q, ep, kind, expect="done"):
    j = st.enqueue(ep["id"], ep["rev"], kind)
    q.notify()
    async with asyncio.timeout(720):
        while st.job(j)["state"] in ("running", "queued", "stopping"):
            if q.task.done():
                q.task.result()
            await asyncio.sleep(0.065)
    job = st.job(j)
    if job["state"] != expect:
        print(
            (st.root / "attempts" / j / "worker.log").read_text(
                "utf8", errors="replace"
            )[-1500:]
        )
        raise AssertionError((kind, job["state"], job["detail"]))
    return st.get(ep["id"])


def change(st, ep, action, **values):
    return st.change(ep["id"], ep["rev"], action, values)


def accept(st, e, stage):
    # Synthetic fixtures only. Exercise the same per-shot review gate as the desk.
    from desk.inspection import plan, required_frames

    results = st.results(e)
    q = plan(e, results)
    assert q["stage"] == stage
    for row in q["rows"]:
        frames = sorted(required_frames(row, results[q["kind"]]))
        e = change(
            st,
            e,
            "reviewShot",
            job=q["job"],
            shot=row["shot"],
            frame=frames[0] if frames else row["first"],
            seen=frames,
            name="Technical test",
            verdict="checked",
            checked=True,
            note="Generated fixture only.",
        )
    return change(
        st,
        e,
        "signPicture",
        stage=stage,
        job=e["versions"]["sample" if stage == "sample" else "render"],
        name="Technical test",
        checked=True,
        note="Synthetic image under test, no program decision.",
    )


def media(st, path, mode="manual"):
    proj = st.project(dict(name="Fixture", mode=mode, language="English"))
    e = st.episode(proj["id"], dict(name="Offset"))
    return st.asset(
        e["id"],
        e["rev"],
        dict(
            id=code(),
            episode=e["id"],
            role="source",
            file=path.name,
            name=path.name,
            size=path.stat().st_size,
            sha=digest(path),
        ),
    )


async def check_media(root):
    st = Store(root)
    q = Runner(st)
    q.start()
    try:
        path = root / "assets" / "wide.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-n",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x180:r=25:d=2",
                "-f",
                "lavfi",
                "-i",
                "sine=r=48000:d=2",
                "-output_ts_offset",
                "0.200",
                "-c:v",
                "ffv1",
                "-c:a",
                "pcm_s16le",
                path,
            ],
            check=True,
        )
        e = media(st, path)
        e = await checked(st, q, e, "probe")
        e = change(st, e, "confirm", confirmed=True, fields="progressive")
        e = await checked(st, q, e, "conform")
        e = change(st, e, "recipe", size=480, treatment="scale")
        e = await checked(st, q, e, "sample")
        e = accept(st, e, "sample")
        e = await checked(st, q, e, "render")
        e = accept(st, e, "picture")
        e = change(
            st,
            e,
            "cues",
            cues=[{"in": 400, "out": 1520, "en": "A first line.\r\nA second line."}],
        )
        e = await checked(st, q, e, "language")
        e = change(
            st,
            e,
            "signLanguage",
            checked=True,
            job=e["versions"]["language"],
            name="Fixture reviewer",
            note="Technical test. No dub or release role.",
        )
        e = await checked(st, q, e, "master")
        proof = st.results(e)["master"]
        dest = root / "editions" / e["versions"]["master"] / "master.mkv"
        meta = info(["-i", dest])
        assert meta["aspect"] == [16, 9] and meta["size"] == [854, 480]
        assert proof["clock"]["lead"] == 200
        payload = (
            subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-copyts",
                    "-i",
                    dest,
                    "-map",
                    "0:s",
                    "-c",
                    "copy",
                    "-f",
                    "srt",
                    "-",
                ]
            )
            .decode("utf8")
            .replace("\r", "")
        )
        assert "00:00:00,400 --> 00:00:01,520\nA first line.\nA second line." in payload
        return dict(
            aspect=meta["aspect"],
            size=meta["size"],
            lead=proof["clock"]["lead"],
            cue=payload.strip(),
            passed=proof["passed"],
        )
    finally:
        await q.close()
        st.close()


async def main(out):
    out.mkdir(parents=True)
    rejects(
        Problem, validate_cues, [{"in": 0, "out": 310, "en": "one\r\n \r\ntwo"}], 480
    )
    rejects(
        Problem, validate_cues, [{"in": 100, "out": 310, "en": "too early"}], 480, 200
    )
    assert (
        validate_cues([{"in": 0, "out": 310, "en": "one\rtwo"}], 480)[0]["en"]
        == "one\ntwo"
    )
    await failed_stop(out)
    (out / "independent").mkdir()
    proof = await check_media(out / "independent")
    proof.update(
        preserved_shutdown_failure=True,
        refused_retry_and_resume=True,
        no_blank_lines=True,
        refused_early_cue=True,
    )
    record(out / "passed.json", proof)
    print(json.dumps(proof))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    asyncio.run(main(p.parse_args().out.resolve()))
