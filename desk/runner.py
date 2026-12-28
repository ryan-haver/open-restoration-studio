"""Serial persistent work queue and owned process containment."""

from __future__ import annotations
import asyncio
import contextlib
import os
import signal
import subprocess
import sys
import time

from . import operations, conversions

from .core import APP, Problem, read, record, require, safe, digest


class Tree:
    """A worker waits for the parent's GO until it belongs to the private tree."""

    def __init__(self):
        self.handle = None
        self.launcher = None
        self.pid = None
        self.name = None
        if os.name == "nt":
            import win32job

            self.name = "Studio-" + os.urandom(16).hex()
            # The Windows venv redirector can give the real interpreter its
            # own job. Keep the launcher's job separate so the interpreter
            # can join a fresh named tools job before starting work.
            try:
                self.launcher = win32job.CreateJobObject(None, self.name + "-launch")
                self.handle = win32job.CreateJobObject(None, self.name)
                level = win32job.JobObjectExtendedLimitInformation
                for job in (self.launcher, self.handle):
                    data = win32job.QueryInformationJobObject(job, level)
                    data["BasicLimitInformation"]["LimitFlags"] |= (
                        win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                    )
                    win32job.SetInformationJobObject(job, level, data)
            except Exception:
                self.close()
                raise

    def attach(self, pid):
        if os.name == "nt":
            import win32api
            import win32con
            import win32job

            handle = win32api.OpenProcess(
                win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid
            )
            try:
                win32job.AssignProcessToJobObject(self.launcher, handle)
            finally:
                handle.Close()
        self.pid = pid

    def start_signal(self):
        require(self.pid, "Attach the worker before starting media tools.")
        if self.name is None:
            return b"GO\n"
        return f"GO {self.name}\n".encode("ascii")

    def kill(self):
        if not self.pid:
            return
        if os.name == "nt":
            import win32job

            try:
                win32job.TerminateJobObject(self.handle, 1)
            finally:
                win32job.TerminateJobObject(self.launcher, 1)
        else:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.pid, signal.SIGKILL)

    def empty(self):
        if not self.pid:
            return True
        if os.name == "nt":
            import win32job

            return all(
                win32job.QueryInformationJobObject(
                    job, win32job.JobObjectBasicAccountingInformation
                )["ActiveProcesses"] == 0
                for job in (self.handle, self.launcher)
            )
        try:
            os.killpg(self.pid, 0)
        except ProcessLookupError:
            return True
        return False

    def close(self):
        try:
            if self.handle is not None:
                self.handle.Close()
                self.handle = None
        finally:
            if self.launcher is not None:
                self.launcher.Close()
                self.launcher = None


def validate_output(path, j):
    result = read(safe(path, "result.json", file=True))
    require(
        result["lease"] == j["lease"] and result["kind"] == j["kind"],
        "Attempt mismatch.",
    )
    for name, meta in result["files"].items():
        f = safe(path, name, file=True)
        require(
            f.stat().st_size == meta["size"] and digest(f) == meta["sha"],
            "A staged artifact failed its final integrity check.",
        )
    return result


class Runner:
    def __init__(self, store, config=None):
        self.store = store
        self.config = config or {}
        self.wake = asyncio.Event()
        self.stopping = False
        self.fault = None
        self.task = None
        self.last_progress = None
        self.gpu_peak = -1
        self.process = None
        self.tree = None

    def start(self):
        self.task = asyncio.create_task(self.loop(), name="production queue")

    def notify(self):
        self.wake.set()

    async def close(self):
        self.stopping = True
        self.notify()
        if self.task:
            await self.task

    async def loop(self):
        try:
            while not self.stopping and not self.fault:
                self.wake.clear()
                j = self.store.claim()
                if j is None:
                    await self.wake.wait()
                    continue
                self.last_progress = time.monotonic()
                self.gpu_peak = -1
                stage = j["kind"]
                trace = j["id"]
                start = self.last_progress
                operations.event("started", trace=trace, stage=stage)
                await self.execute(j)
                operations.event("finished", trace=trace, stage=stage,
                                 state=self.store.job_state(trace),
                                 seconds=round(time.monotonic()-start,3),
                                 gpuPeakBytes=self.gpu_peak)
                self.last_progress = None
        except Exception:
            operations.event("queue_fault")
            self.fault = (
                "Queue stopped unexpectedly. Check storage and restart the desk."
            )
            raise

    async def execute(self, j):
        st = self.store
        attempt = safe(st.root, "attempts", j["id"])
        tree = None
        proc = None
        sample = None
        state = "failed"
        detail = "Could not start the local worker. Check the installation."
        result = None
        transient = False
        try:
            attempt.mkdir()
            spec = st.specification(j)
            spec["providers"] = self.config.get("providers", {})
            spec["inbox"] = self.config.get("inbox", str(st.root / "inbox"))
            record(attempt / "input.json", spec)
            tree = Tree()
            env = os.environ.copy()
            env.pop("STUDIO_TEAM_FILE", None)
            env.update(
                PYTHONUNBUFFERED="1",
                HF_HUB_OFFLINE="1",
                TRANSFORMERS_OFFLINE="1",
                HF_HUB_DISABLE_TELEMETRY="1",
                TEMP=str(attempt),
                TMP=str(attempt),
                TMPDIR=str(attempt),
                PYTHONUTF8="1",
                PYTHONDONTWRITEBYTECODE="1",
            )
            opts = (
                {"creationflags": subprocess.CREATE_NO_WINDOW}
                if os.name == "nt"
                else {"start_new_session": True}
            )
            with (attempt / "worker.log").open("xb") as log:
                proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-B",
                    "-m",
                    "desk.worker",
                    str(attempt),
                    stdin=asyncio.subprocess.PIPE,
                    stdout=log,
                    stderr=log,
                    cwd=APP,
                    env=env,
                    **opts,
                )
                self.process = proc
                self.tree = tree
                tree.attach(proc.pid)
                st.progress(j, proc.pid, "Starting", None)
                proc.stdin.write(tree.start_signal())
                await proc.stdin.drain()
                prior = None
                next_sample = 0
                while proc.returncode is None:
                    if sample and sample.done():
                        self.gpu_peak = max(self.gpu_peak, sample.result())
                        sample = None
                    if self.config.get("providers") and not sample and time.monotonic() >= next_sample:
                        next_sample = time.monotonic() + 5
                        sample = asyncio.create_task(asyncio.to_thread(operations.gpu_used))
                    if self.stopping or st.job_state(j["id"]) == "stopping":
                        tree.kill()
                        state = "interrupted" if self.stopping else "cancelled"
                        detail = (
                            "Stopped. Review the last verified stage before retrying."
                        )
                        break
                    progress = attempt / "progress.json"
                    if progress.is_file():
                        with contextlib.suppress(OSError, ValueError):
                            update = read(progress)
                            if update != prior:
                                st.progress(
                                    j, proc.pid, update["step"], update["percent"]
                                )
                                prior = update
                                self.last_progress = time.monotonic()
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=0.24)
                    except asyncio.TimeoutError:
                        pass
                await asyncio.wait_for(proc.wait(), timeout=10)
                if state == "failed":
                    if proc.returncode == 0:
                        st.progress(j, proc.pid, "Checking files", 99)
                        result = await asyncio.to_thread(
                            validate_output, attempt / "output", j
                        )
                        detail = "Verified"
                        state = "done"
                    elif (attempt / "error.json").is_file():
                        problem = read(attempt / "error.json")
                        detail = problem["error"]
                        transient = problem.get("transient") is True
                    else:
                        detail = "Worker exited early. Check space and the local tools, then retry."
        except Problem as exc:
            detail = str(exc)
        except Exception as e:
            detail = (
                "Local job failed ("
                + type(e).__name__
                + "). Check installation and workspace storage."
            )
        finally:
            try:
                if tree is not None and tree.pid:
                    if not tree.empty():
                        tree.kill()
                elif proc and proc.returncode is None:
                    proc.kill()
                if proc:
                    if proc.stdin:
                        proc.stdin.close()
                    await asyncio.wait_for(proc.wait(), timeout=6)
                if tree:
                    for _ in range(50):
                        if tree.empty():
                            break
                        await asyncio.sleep(0.1)
                    require(tree.empty(), "Child process still shutting down.")
            except Exception:
                self.fault = "Could not verify worker shutdown. Stop the desk and check remaining work before restarting."
                state = "interrupted"
                detail = self.fault
                st.shutdown_hold(j["id"])
            finally:
                if tree:
                    tree.close()
                self.tree = None
                self.process = None
        if sample:
            self.gpu_peak = max(self.gpu_peak, await sample)
        try:
            st.finish(j, state, detail, result, transient=transient)
        except (OSError, ValueError):
            st.finish(
                j, "failed", "Could not publish this attempt. Check space and retry."
            )
        if not self.fault and j["kind"] in conversions.KINDS and st.job_state(j["id"]) != "done":
            try:
                await asyncio.to_thread(conversions.clean_stage, st.root, j)
            except (OSError, ValueError, KeyError, TypeError):
                operations.event("conversion_cleanup_pending", trace=j["id"])
