"""Production invariants on private fixtures. Always use an empty output folder."""

from __future__ import annotations
import argparse
import asyncio
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desk.core import Problem, Conflict, code, digest, ownership, record, space
from desk.intake import checksum
from desk.media import clock, info
from desk.runner import Runner, Tree, validate_output
from desk.store import Store, validate_cues
from desk_cases import test_source


def rejects(exc, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc:
        return
    raise AssertionError(fn.__name__)


def attach(st):
    project = st.project(dict(name="One", language="English", mode="manual"))
    ep = st.episode(project["id"], {"name": "Camera"})
    path = st.root / "assets" / (code() + ".mkv")
    test_source(path)
    return st.asset(
        ep["id"],
        ep["rev"],
        dict(
            id=code(),
            role="source",
            episode=ep["id"],
            name=path.name,
            file=path.name,
            size=path.stat().st_size,
            sha=digest(path),
        ),
    )


def transactions(root):
    with ownership(root):
        rejects(Problem, lambda: ownership(root).__enter__())
        st = Store(root)
        ep = attach(st)
        key = ep["id"]
        r = ep["rev"]
        j = st.enqueue(key, r, "probe")
        rejects(Conflict, st.enqueue, key, r, "probe")
        st.pause(True)
        assert st.claim() is None
        st.cancel(j)
        assert st.job(j)["state"] == "cancelled"
        b = st.retry(j)
        assert st.job(b)["previous"] == j
        st.pause(False)
        active = st.claim()
        assert active["id"] == b
        st.finish(active | dict(lease=code()), "failed", "stale")
        assert st.job(b)["state"] == "running"
        rejects(
            Problem,
            st.finish,
            active,
            "done",
            "mismatch",
            dict(lease=code(), kind="probe"),
        )
        ep = st.change(key, r, "selection", {"audio": 0})
        rejects(Conflict, st.change, key, r, "selection", {"audio": 0})
        st.finish(active, "done", "old", {})
        assert st.job(b)["state"] == "superseded" and not st.get(key)["versions"]
        jid = st.enqueue(key, ep["rev"], "probe")
        ep = st.change(key, ep["rev"], "selection", {})
        assert st.claim() is None and st.job(jid)["state"] == "superseded"
        job = st.enqueue(key, ep["rev"], "probe")
        lease = st.claim()
        parallel = attach(st)
        queue = st.enqueue(parallel["id"], parallel["rev"], "probe")
        st.close()
        st = Store(root)
        assert st.paused() and st.claim() is None
        assert st.job(job)["state"] == "interrupted"
        st.finish(lease, "done", "late", {})
        assert not st.get(key)["versions"]
        st.pause(False)
        j = st.claim()
        assert j["id"] == queue
        st.cancel(queue)
        st.finish(j, "done", "late", {})
        assert (
            st.job(queue)["state"] == "cancelled"
            and not st.get(parallel["id"])["versions"]
        )
        st.close()
    with patch("desk.core.shutil.disk_usage") as usage:
        usage.return_value.free = 1024
        rejects(Problem, space, root)
    rejects(
        Problem,
        validate_cues,
        [{"in": 0, "out": 100, "en": "a"}, {"in": 99, "out": 200, "en": "b"}],
        200,
    )
    rejects(Problem, validate_cues, [{"in": 0, "out": 201, "en": "end"}], 200)
    f = root / "first.dat"
    f.write_bytes(b"fixture")
    record(
        root / "result.json",
        dict(
            lease=lease["lease"],
            kind="probe",
            files={f.name: dict(sha=digest(f), size=7)},
        ),
    )
    validate_output(root, lease)
    f.write_bytes(b"changed")
    rejects(Problem, validate_output, root, lease)
    data = (
        b"\x00\x00\x01\xba" + bytes(10) + b"\x00\x00\x01\xe0\x00\x00\x30" + bytes(2027)
    )
    rejects(Problem, checksum, hashlib.sha256(), data, ".iso")


def fields_and_gaps(root):
    for case, opts in [
        (
            "field",
            ["-vf", "setfield=tff", "-flags", "+ilme+ildct", "-c:v", "mpeg2video"],
        ),
        ("gap", ["-af", "aselect=not(between(t\\,1\\,1.5))", "-c:v", "ffv1"]),
        (
            "jump",
            [
                "-vf",
                "select=not(eq(n\\,4))",
                "-fps_mode",
                "passthrough",
                "-c:v",
                "ffv1",
            ],
        ),
    ]:
        path = root / (case + ".mkv")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-n",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x240:r=25:d=3",
                "-f",
                "lavfi",
                "-i",
                "sine=r=48000:d=3",
                *opts,
                "-c:a",
                "pcm_s16le",
                path,
            ],
            check=True,
        )
        args = ["-i", path]
        meta = info(args)
        rejects(Problem, clock, args, meta)
        if case == "field":
            assert clock(args, meta, 0, True)["frames"] == 75


def child_probe(encoder=False):
    from desk.worker import guard

    guard()
    child = subprocess.Popen(
        [
            "ffmpeg",
            "-hide_banner",
            "-v",
            "error",
            "-nostdin",
            "-re",
            "-f",
            "lavfi",
            "-i",
            "color=size=64x48:rate=5:duration=12",
            "-f",
            "null",
            "-",
        ]
        if encoder
        else [sys.executable, "-B", "-c", "import time;time.sleep(12)"],
        stdin=subprocess.DEVNULL,
    )
    print(child.pid, flush=True)
    child.wait()


def tree_case(crash, encoder=False):
    import psutil

    tree = Tree()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-B",
            __file__,
            "--child",
            *(["--encoder"] if encoder else []),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        start_new_session=os.name != "nt",
    )
    try:
        tree.attach(proc.pid)
        proc.stdin.write(tree.start_signal())
        proc.stdin.flush()
        pid = int(proc.stdout.readline())
        child = psutil.Process(pid)
        if os.name == "nt":
            import win32job

            stats = win32job.QueryInformationJobObject(
                tree.handle, win32job.JobObjectBasicAccountingInformation
            )
            assert stats["ActiveProcesses"] >= 2, "A direct tool is outside the job"
        if crash:
            if os.name == "nt":
                tree.close()
            else:
                proc.stdin.close()
        else:
            tree.kill()
        proc.wait(timeout=6)
        for _ in range(60):
            try:
                if not child.is_running() or child.status() == psutil.STATUS_ZOMBIE:
                    break
            except psutil.NoSuchProcess:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Descendant survived")
        if not crash:
            # A process may exit before the init process reaps its entire group.
            # Use the same upper bound as the production runner.
            for _ in range(50):
                if tree.empty():
                    break
                time.sleep(0.1)
            assert tree.empty()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        if not proc.stdin.closed:
            proc.stdin.close()
        proc.stdout.close()
        tree.close()


async def until(condition):
    async with asyncio.timeout(35):
        while not condition():  # noqa: ASYNC110 - observe external worker and database state
            await asyncio.sleep(0.008)


async def real_queue(root):
    st = Store(root)
    ep = attach(st)
    q = Runner(st)
    q.start()
    try:
        j = st.enqueue(ep["id"], ep["rev"], "probe")
        q.notify()
        await until(lambda: q.tree and q.tree.pid)
        st.cancel(j)
        await until(lambda: st.job(j)["state"] == "cancelled")
        assert q.tree is None and not q.fault
        retry = st.retry(j)
        q.notify()
        await until(lambda: st.job(retry)["state"] == "done")
        ep = st.get(ep["id"])
        assert ep["versions"] == {"probe": retry}
        current = st.enqueue(ep["id"], ep["rev"], "probe")
        q.notify()
        await until(lambda: q.tree and q.tree.pid)
        await q.close()
        assert st.job(current)["state"] == "interrupted"
        assert not q.fault and st.get(ep["id"])["versions"] == ep["versions"]
        asset = st.data("assets", ep["draft"]["source"])
        with (root / "assets" / asset["file"]).open("ab") as f:
            f.write(b"edited")
        q = Runner(st)
        q.start()
        assert st.paused()
        st.pause(False)
        changed = st.retry(current)
        q.notify()
        await until(lambda: st.job(changed)["state"] == "failed")
        assert "changed" in st.job(changed)["detail"]
        assert st.get(ep["id"])["versions"] == ep["versions"]
    finally:
        await q.close()
        st.close()


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out", type=Path)
    a.add_argument("--child", action="store_true")
    a.add_argument("--encoder", action="store_true")
    args = a.parse_args()
    if args.child:
        child_probe(args.encoder)
    else:
        assert args.out and __debug__
        root = args.out.resolve()
        root.mkdir(parents=True)
        transactions(root)
        fields_and_gaps(root)
        for encoder in (False, True):
            tree_case(False, encoder)
            tree_case(True, encoder)
        asyncio.run(real_queue(root))
        assert not any(
            key in sys.modules
            for key in ("torch", "transformers", "onnxruntime", "spandrel")
        )
        summary = dict(
            os=os.name,
            passed=[
                "exclusive writer",
                "no duplicate queue",
                "lease and revision fencing",
                "pause and restart",
                "superseded edit",
                "decline staged change",
                "disk reserve",
                "invalid cue timing",
                "scrambled flag",
                "field and timestamp holds",
                "cancel Python and FFmpeg descendants",
                "parent loss for Python and FFmpeg",
                "cancel retry shutdown",
                "source identity",
                "manual without model imports",
            ],
        )
        record(root / "passed.json", summary)
        print(summary)
