"""No child can launch until the production service has established containment."""

from __future__ import annotations
import os
import signal
import sys
import traceback
from pathlib import Path
from .core import Problem, digest, ident, read, record, require, safe


def _windows_tools(name):
    """Verify native children as well as Python children in this single-use worker.

    Some packaged Windows interpreters launch FFmpeg outside the parent's job.
    Reopen the named job only for each check. A permanent handle here would
    defeat kill-on-close if the desk exited. The server process is unchanged.
    """
    import subprocess

    import win32api
    import win32con
    import win32job

    def bind(handle):
        job = win32job.OpenJobObject(
            win32job.JOB_OBJECT_QUERY | win32job.JOB_OBJECT_ASSIGN_PROCESS, False, name
        )
        try:
            if not win32job.IsProcessInJob(handle, job):
                win32job.AssignProcessToJobObject(job, handle)
            require(
                win32job.IsProcessInJob(handle, job),
                "The local tool is outside this worker's job. Check the installation.",
            )
        finally:
            job.Close()

    # A Windows venv may start a launcher followed by the actual interpreter.
    # Join the same owner job before importing or running any processing code.
    bind(win32api.GetCurrentProcess())

    class OwnedTool(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            # Only touch the direct child we just started and whose process
            # handle we still hold. Never enumerate or terminate other jobs.
            try:
                handle = win32api.OpenProcess(
                    win32con.PROCESS_QUERY_INFORMATION
                    | win32con.PROCESS_SET_QUOTA
                    | win32con.PROCESS_TERMINATE,
                    False,
                    self.pid,
                )
                try:
                    bind(handle)
                finally:
                    handle.Close()
            except Exception as exc:
                if self.poll() is not None:
                    return
                self.kill()
                self.wait(timeout=5)
                for stream in (self.stdin, self.stdout, self.stderr):
                    if stream:
                        stream.close()
                raise Problem(
                    "Windows could not supervise this tool. Check the worker environment."
                ) from exc

    # Installed only after the isolated worker handshake. Covers run(),
    # check_output() and Popen() in the media modules and review importer.
    subprocess.Popen = OwnedTool


def guard():
    signal_line = sys.stdin.buffer.readline(64)
    if os.name == "nt":
        import re

        match = re.fullmatch(rb"GO (Studio-[0-9a-f]{32})\n", signal_line)
        if not match:
            raise SystemExit(2)
        _windows_tools(match[1].decode("ascii"))
        return None
    if signal_line != b"GO\n":
        raise SystemExit(2)
    import select

    worker = os.getpid()
    if os.getpgrp() != worker:
        raise SystemExit(3)
    parent, child = os.pipe()
    guardian = os.fork()
    if guardian == 0:
        os.close(child)
        try:
            while True:
                ready, _, _ = select.select([parent, 0], [], [], 0.3)
                if parent in ready and os.read(parent, 1) == b"Q":
                    os._exit(0)
                if os.getppid() != worker or 0 in ready:
                    os.killpg(worker, signal.SIGKILL)
        finally:
            os._exit(1)
    os.close(parent)
    return guardian, child


def work(attempt):
    from .media import run_stage

    spec = read(attempt / "input.json")
    root = Path(spec["root"])
    require(
        attempt == safe(root, "attempts", ident(spec["id"])), "Unexpected working area."
    )
    output = attempt / "output"
    output.mkdir()

    def report(step, percent=None):
        record(attempt / "progress.json", dict(step=step, percent=percent))

    report("Checking input")
    result = run_stage(spec, output, report)
    report("Verifying result", 96)
    files = {}
    for path in output.iterdir():
        safe(output, path.name, file=True)
        files[path.name] = {"size": path.stat().st_size, "sha": digest(path)}
    record(
        output / "result.json",
        dict(**result, lease=spec["lease"], kind=spec["kind"], files=files),
    )


if __name__ == "__main__":
    guard_id = guard()
    attempt = Path(sys.argv[1]).resolve()
    try:
        work(attempt)
    except Exception as exc:
        if isinstance(exc, Problem):
            error = str(exc)
        else:
            error = "Could not process this input. Check the selected streams, file and available tools."
            traceback.print_exc(limit=7)
        import errno

        # Only positive OS file-busy diagnoses permit a single automatic retry.
        transient = isinstance(exc, OSError) and (
            exc.errno in (errno.EBUSY, errno.EAGAIN, getattr(errno, "ETXTBSY", -11))
            or getattr(exc, "winerror", None) in (32, 33)
        )
        record(attempt / "error.json", {"error": error[:350], "transient": transient})
        raise SystemExit(1) from exc
    finally:
        if guard_id:
            os.write(guard_id[1], b"Q")
            os.close(guard_id[1])
            os.waitpid(guard_id[0], 0)
