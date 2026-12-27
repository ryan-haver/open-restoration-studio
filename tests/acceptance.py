"""Run the Studio acceptance suite in a new, owned output directory."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from aiohttp.test_utils import TestServer

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))


async def server(library, outputs, tmp):
    from studio import Project, application, media_mounts

    project = Project(library, media_mounts(library, outputs))
    service = TestServer(application(project, tmp, ["127.0.0.1"]), host="127.0.0.1")
    await service.start_server()
    return service


async def suite(args):
    from studio import windows_disconnect

    if sys.platform == "win32":
        asyncio.get_running_loop().set_exception_handler(windows_disconnect)
    result = args.output.resolve()
    result.mkdir(exist_ok=False)
    env = dict(
        os.environ,
        STUDIO_QA_OUT=str(result),
        PYTHONDONTWRITEBYTECODE="1",
        TEMP=str(result),
        TMP=str(result),
        TMPDIR=str(result),
    )
    for key in (
        "STUDIO_TEAM_FILE",
        "STUDIO_URL",
        "STUDIO_TEST_CATALOG",
        "STUDIO_SRT_DIR",
        "STUDIO_EMPTY_URL",
        "STUDIO_EDITION_URL",
    ):
        env.pop(key, None)
    if args.library:
        env["STUDIO_TEST_CATALOG"] = str(args.library.resolve() / "catalog.json")
    if args.srt_dir:
        env["STUDIO_SRT_DIR"] = str(args.srt_dir.resolve())

    async def run(*cmd):
        # A worker thread lets the test server continue answering browser requests on Windows.
        await asyncio.to_thread(subprocess.run, list(cmd), cwd=APP, env=env, check=True)

    stage = args.only
    if stage in ("all", "synthetic"):
        await run(sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests")
        await run("node", HERE / "clocks.mjs")
    if stage in ("all", "synthetic", "recovery", "review"):
        await run(sys.executable, "-B", HERE / "media_cases.py")
        for channel in args.browsers:
            if stage != "recovery":
                for job in [
                    "ui",
                    "notes",
                    "audio",
                    "stall",
                    "takes",
                    "callback",
                    "markers",
                    "offsets",
                ]:
                    await run("node", HERE / "regressions.cjs", channel, job)
            with tempfile.TemporaryDirectory(dir=result) as scratch:
                temp = Path(scratch)
                lib = result / "synthetic-AV" / "exact"
                servers = []
                try:
                    other = temp / "renamed"
                    other.mkdir()
                    shutil.copyfile(lib / "review.mp4", other / "review.mp4")
                    catalog = json.loads((lib / "catalog.json").read_bytes())
                    catalog["catalog"]["name"] = "Renamed"
                    (other / "catalog.json").write_text(
                        json.dumps(catalog), encoding="utf8"
                    )
                    for n, key in enumerate(
                        ("STUDIO_URL", "STUDIO_EMPTY_URL", "STUDIO_EDITION_URL")
                    ):
                        service = await server(
                            other if n == 2 else lib, temp, temp / f"state-{n}"
                        )
                        servers.append(service)
                        env[key] = str(service.make_url("/")).rstrip("/")
                    await run("node", HERE / "recovery.cjs", channel)
                finally:
                    for service in servers:
                        await service.close()
    if stage == "pilots" and not args.library:
        raise ValueError("Supply a read-only pilot library")
    if args.library and stage in ("all", "pilots"):
        with tempfile.TemporaryDirectory(dir=result) as scratch:
            service = await server(
                args.library.resolve(), args.outputs.resolve(), Path(scratch)
            )
            try:
                env["STUDIO_URL"] = str(service.make_url("/")).rstrip("/")
                for channel in args.browsers:
                    await run("node", HERE / "check-ui.cjs", channel)
            finally:
                await service.close()


if __name__ == "__main__":
    flags = argparse.ArgumentParser(description=__doc__)
    flags.add_argument("--output", required=True, type=Path)
    flags.add_argument("--library", type=Path)
    flags.add_argument("--outputs", type=Path, default=APP.parent.parent)
    flags.add_argument("--srt-dir", type=Path)
    flags.add_argument(
        "--browsers",
        nargs="+",
        choices=["chrome", "msedge"],
        default=["chrome", "msedge"],
    )
    flags.add_argument(
        "--only", choices=["all", "synthetic", "pilots", "recovery", "review"], default="all"
    )
    asyncio.run(suite(flags.parse_args()))
