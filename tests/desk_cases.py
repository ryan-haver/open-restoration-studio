"""Real projects process, disposable media and isolated browser. No model imports."""

from __future__ import annotations
import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

APP = Path(__file__).resolve().parents[1]


def test_source(path):
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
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
            "sine=frequency=700:sample_rate=48000:duration=3",
            "-f", "lavfi", "-i", "sine=frequency=1050:sample_rate=48000:duration=3",
            "-map", "0:v", "-map", "1:a", "-map", "2:a",
            "-c:v",
            "ffv1",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        check=True,
    )


@contextmanager
def server(folder, extra=()):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    client = build_opener(ProxyHandler({}))
    env = os.environ.copy()
    with (folder / "server.log").open("xb") as log:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-B",
                APP / "projects.py",
                "--desktop",
                "--port",
                str(port),
                "--max-runtime",
                "420",
                "--production-root",
                str(folder / "workspace"),
                *extra,
            ],
            cwd=APP,
            env=env,
            stdout=log,
            stderr=log,
        )
        key = None
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Server could not start.")
                try:
                    with client.open(base + "/v1/desk", timeout=1) as r:
                        key = json.load(r)["guard"]
                        break
                except OSError:
                    time.sleep(0.1)
            if not key:
                raise RuntimeError("Timeout opening desk.")
            yield base
        finally:
            try:
                if key and proc.poll() is None:
                    req = Request(
                        base + "/v1/quit",
                        b"{}",
                        headers={
                            "Origin": base,
                            "X-Desk-Key": key,
                            "Content-Type": "application/json",
                        },
                    )
                    with client.open(req, timeout=5):
                        pass
                    proc.wait(timeout=18)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)


def practice(root, channel):
    with server(root) as base:
        subprocess.run(
            [
                "node",
                APP / "tests/check-projects.cjs",
                base,
                str(root),
                channel,
                "practice",
            ],
            cwd=APP,
            timeout=300,
            check=True,
        )
    result = json.loads((root / "browser.json").read_bytes())
    assert not result["errors"] and result["events"]
    (root / "passed.json").write_text(json.dumps(result, indent=2), "utf8")


def browser(root, channel):
    test_source(root / "example.mkv")
    inbox = root / "workspace" / "inbox"
    inbox.mkdir(parents=True)
    for n in [1, 2]:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(root / "example.mkv"),
                "-metadata",
                f"title=Example {n}",
                "-c",
                "copy",
                str(inbox / f"Scene {n}.mkv"),
            ],
            check=True,
        )
    with server(root) as base:
        subprocess.run(
            ["node", APP / "tests/check-projects.cjs", base, str(root), channel],
            cwd=APP,
            timeout=350,
            check=True,
        )
    result = json.loads((root / "browser.json").read_bytes())
    assert not result["errors"]
    f = root / "checked.mkv"
    package = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-B",
                str(APP / "tools" / "verify_delivery.py"),
                str(root / "delivery.zip"),
                "--manifest-sha256",
                (root / "manifest.sha256").read_text().strip(),
            ],
            cwd=root,
        )
    )
    manifest = package["manifest"]
    assert package["verified"] and manifest["goal"] == "english"
    assert manifest["frames"] == 75 and manifest["originalSamples"] == 144000
    assert set(manifest["files"]) == {"master.mkv", "english.srt", "english.ass"}
    assert (
        manifest["files"]["master.mkv"]["sha256"]
        == hashlib.sha256(f.read_bytes()).hexdigest()
    )
    result["package"] = sorted(manifest["files"])
    raw = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-show_streams",
                "-of",
                "json",
                str(f),
            ]
        )
    )
    video, audio, english = raw["streams"]
    assert audio["codec_type"] == "audio"
    assert video["nb_read_frames"] == "75" and video["avg_frame_rate"] == "25/1"
    assert english["tags"]["language"] == "eng"

    def pcm(p, track=0):
        return subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(p), "-map", f"0:a:{track}", "-f", "s16le", "-"]
        )

    preserved = pcm(f)
    assert preserved != pcm(root / "example.mkv")
    assert preserved == pcm(root / "example.mkv", 1) and len(preserved) == 288000
    # Reopen the independently restored archive after the browser and writer stop.
    from zipfile import ZipFile
    from desk.backup import restore

    with tempfile.TemporaryDirectory(dir=root) as recovery:
        target = Path(recovery) / "restored"
        bundle, = (root / "workspace" / "backups").glob("*.zip")
        restore(bundle, target, (root / "backup.sha256").read_text().strip())
        converted, = (target / "editions").glob("*/derivative.zip")
        with ZipFile(converted) as archive:
            receipt = json.loads(archive.read("conversion.json"))
            assert receipt["approved"] is False and receipt["profile"] == "screening"
            assert receipt["inputManifest"] == (root / "manifest.sha256").read_text().strip()
            for name, expected in receipt["files"].items():
                assert hashlib.sha256(archive.read(name)).hexdigest() == expected
    result.update(
        restoredConversion=True,
        decoded_frames=75,
        audio_samples=len(preserved) // 2,
        pcm=hashlib.sha256(preserved).hexdigest(),
        clock=video["avg_frame_rate"],
        language="eng",
    )
    (root / "passed.json").write_text(json.dumps(result, indent=2), "utf8")
    print("Independent decode passed")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True)
    args.add_argument("--browser", choices=["chrome", "msedge"], default="chrome")
    args.add_argument(
        "--practice",
        action="store_true",
        help="Use the built-in practice project in a clean workspace.",
    )
    args.add_argument("--paired", action="store_true", help="Run both views on fresh independent workspaces.")
    a = args.parse_args()
    folder = a.out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    if a.paired and not a.practice:
        fallback = json.loads(subprocess.check_output(
            [sys.executable, "-B", APP / "tests/map_browser.py", "--browser", a.browser],
            cwd=APP, timeout=200,
        ))
    run = practice if a.practice else browser
    if a.paired:
        os.environ["STUDIO_CASE_VIEW"] = "Advanced"
        with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
            run(Path(temp), a.browser)
            other = json.loads((Path(temp) / "passed.json").read_bytes())
    os.environ["STUDIO_CASE_VIEW"] = "Easy"
    run(folder, a.browser)
    if a.paired:
        path = folder / "passed.json"
        result = json.loads(path.read_bytes())
        for field in ("widths", "events", "version", "clock", "decoded_frames",
                      "audio_samples", "pcm", "package", "language"):
            if result.get(field) != other.get(field):
                raise RuntimeError(f"Easy and Advanced differ on {field}.")
        result["actions"].extend(other["actions"])
        if not a.practice:
            result["fallback"] = fallback
        path.write_text(json.dumps(result, indent=2), "utf8")
