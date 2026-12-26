"""Run the private production desk. The legacy review service is independent."""

from __future__ import annotations
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import webbrowser
from urllib.request import ProxyHandler, build_opener
from aiohttp import web
from desk.providers import configured
from desk.core import APP, Problem, ownership, require, fingerprint, read, safe
from desk.http import board
from studio import windows_disconnect


async def serve(a, root, inbox):
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    if sys.platform == "win32":
        loop.set_exception_handler(windows_disconnect)
    if os.name == "posix":
        loop.add_signal_handler(signal.SIGTERM, stop.set)
    app = board(
        root,
        inbox,
        ["localhost", "127.0.0.1", "::1", *a.allowed_host,
         *(h.strip().lower() for h in os.getenv("STUDIO_ALLOWED_HOSTS", "").split(",") if h.strip())],
        stop if a.desktop else None,
        configured(a.providers),
    )
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=10)
    try:
        await runner.setup()
        await web.TCPSite(runner, a.bind, a.port).start()
        print(
            f"Restoration Studio projects available at {a.bind}:{a.port}.", flush=True
        )
        if a.open:
            webbrowser.open(f"http://127.0.0.1:{a.port}/")
        if a.max_runtime:
            loop.call_later(a.max_runtime, stop.set)
        await stop.wait()
    finally:
        await runner.cleanup()
        if os.name == "posix":
            loop.remove_signal_handler(signal.SIGTERM)


def select_inbox(root, external):
    inbox = external.absolute() if external else root / "inbox"
    require(
        inbox.resolve() == inbox
        and not inbox.is_relative_to(APP)
        and not APP.is_relative_to(inbox)
        and (
            inbox == root / "inbox"
            or (
                inbox.is_dir()
                and not root.is_relative_to(inbox)
                and not inbox.is_relative_to(root)
            )
        ),
        "Choose a media folder outside the application and production root, or use the built-in inbox.",
    )
    return inbox


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--production-root", type=Path, default=APP.parent / "production")
    p.add_argument(
        "--inbox", type=Path, help="Optional read-only folder of local programs"
    )
    p.add_argument("--bind", default="127.0.0.1", choices=("127.0.0.1", "0.0.0.0"))
    p.add_argument("--port", type=int, default=8777)
    p.add_argument("--providers", type=Path, help="Local private adapter manifest")
    p.add_argument("--desktop", action="store_true")
    p.add_argument(
        "--workstation",
        action="store_true",
        help="Use the private projects.local.json beside app if present",
    )
    p.add_argument("--open", action="store_true")
    p.add_argument("--allowed-host", action="append", default=[])
    p.add_argument("--max-runtime", type=int, default=0)
    a = p.parse_args()
    require(
        0 < a.port < 65536 and (not (a.open or a.desktop) or a.bind == "127.0.0.1"),
        "Use a private workstation port.",
    )
    if a.workstation:
        require(
            a.desktop and not a.inbox and not a.providers,
            "Use the desktop launcher or pass explicit paths, without mixing them.",
        )
        settings = safe(APP.parent, "projects.local.json")
        if settings.exists():
            try:
                opts = read(safe(APP.parent, settings.name, file=True))
            except (ValueError, OSError) as exc:
                raise Problem(
                    "Check projects.local.json or move it aside to start with the local inbox."
                ) from exc
            require(
                isinstance(opts, dict)
                and not set(opts) - {"inbox", "providers"}
                and type(opts.get("providers", False)) is bool,
                "Check the private inbox and providers settings.",
            )
            if opts.get("providers"):
                a.providers = safe(APP.parent, "providers.local.json", file=True)
            if "inbox" in opts:
                require(
                    isinstance(opts["inbox"], str)
                    and Path(opts["inbox"]).is_absolute(),
                    "Set an absolute inbox location.",
                )
                a.inbox = Path(opts["inbox"])
    root = a.production_root.absolute()
    require(
        root == root.resolve()
        and not root.is_relative_to(APP)
        and all(
            not root.is_relative_to(APP.parent / n)
            for n in ("library", "work", "rollback")
        ),
        "Choose a separate writable project folder without links.",
    )
    inbox = select_inbox(root, a.inbox)
    root.mkdir(parents=True, exist_ok=True)
    require(
        all(shutil.which(x) for x in ("ffprobe", "ffmpeg")),
        "Install the local FFmpeg and FFprobe tools first.",
    )
    expected = os.environ.get("STUDIO_EXPECT_BUILD", "")
    require(
        not expected or os.environ.get("STUDIO_BUILD") == expected,
        "Unexpected image identity.",
    )
    if a.open and (root / "production.sqlite3").is_file():
        try:
            with build_opener(ProxyHandler({})).open(
                f"http://127.0.0.1:{a.port}/readyz", timeout=1
            ) as r:
                live = json.load(r)
        except (OSError, ValueError):
            pass
        else:
            if (
                live.get("role") == "projects"
                and live.get("protocol") == 1
                and live.get("workspace") == fingerprint(str(root))
            ):
                webbrowser.open(f"http://127.0.0.1:{a.port}/")
                return
    with ownership(root):
        asyncio.run(serve(a, root, inbox))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Problem as exc:
        sys.exit(str(exc))
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(
            f"Studio could not open the requested folders, tools or private configuration ({type(exc).__name__}). Check the installation and project paths."
        )
