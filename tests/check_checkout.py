"""Exercise a clean checkout with generated signals and no user media or model files."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

APP = Path(__file__).resolve().parents[1]


def source():
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=APP, stderr=subprocess.DEVNULL, timeout=20, text=True
        ).strip()

    if not (APP / ".git").exists():
        return {"commit": None, "clean": None}
    return {
        "commit": git("rev-parse", "--verify", "HEAD"),
        "clean": not git("status", "--porcelain", "--untracked-files=normal"),
    }


def checks(browsers, profiles, suite=False):
    py = [sys.executable, "-B"]
    yield "features", [*py, "-m", "desk.features"], False
    yield "unit", [*py, "tests/run_units.py"], False
    yield "clock", ["node", "tests/clocks.mjs"], False
    yield "series", ["node", "tests/series.mjs"], False
    for test in ("desk_proofs", "desk_regression", "picture_alignment", "master_cases"):
        yield test, [*py, f"tests/{test}.py"], True
    if suite:
        yield (
            "picture_cases",
            [*py, "tests/picture_cases.py", "--cases", "normal"],
            True,
        )
        yield "dialogue_cases", [*py, "tests/dialogue_cases.py"], True
    for browser in dict.fromkeys(browsers):
        cmd = [*py, "tests/desk_cases.py", "--browser", browser, "--paired"]
        yield browser + "-practice", [*cmd, "--practice"], True
        yield browser + "-projects", cmd, True
        if suite:
            yield (
                browser + "-review",
                [*py, "tests/acceptance.py", "--only", "review", "--browsers", browser],
                True,
            )
    if profiles:
        yield "profiles", [*py, "tests/check_deployments.py"], False


def exercise(folder, label, cmd, use_out):
    # Pass only isolated test roots. The browser fixtures bind to random loopback ports.
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("STUDIO_", "COMFYUI_"))
        and k.upper() not in {"FFREPORT", "PYTHONOPTIMIZE", "PYTHONPYCACHEPREFIX"}
    }
    env.update(
        TEMP=str(folder),
        TMP=str(folder),
        TMPDIR=str(folder),
        STUDIO_QA_OUT=str(folder),
        STUDIO_TEST_OUTPUT=str(folder),
        STUDIO_COMPACT_TESTS="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1",
        NODE_DISABLE_COMPILE_CACHE="1",
        PYTHONPATH=str(APP)
        + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""),
    )
    proof = folder / "case"
    if use_out:
        cmd = [*cmd, "--output" if label.endswith("-review") else "--out", str(proof)]
    started = time.monotonic()
    print("Checking", label, flush=True)
    result = subprocess.run(
        cmd,
        cwd=APP,
        env=env,
        stdin=subprocess.DEVNULL,
        check=True,
        stdout=subprocess.PIPE if label in ("features", "profiles") else None,
    )
    detail = {"test": label, "seconds": round(time.monotonic() - started, 2)}
    if label in ("features", "profiles"):
        detail["result"] = json.loads(result.stdout)
    elif label == "unit":
        detail.update(json.loads((folder / "units.json").read_bytes()))
    elif label.endswith("-review"):
        browser = label.split("-")[0]
        recovered = json.loads((proof / f"restore-{browser}.json").read_bytes())
        jobs = [
            "ui",
            "notes",
            "audio",
            "stall",
            "takes",
            "callback",
            "markers",
            "offsets",
        ]
        for job in jobs:
            row = json.loads((proof / f"{browser}-{job}.json").read_bytes())
            if row["errors"] or row["browser"] != recovered["version"]:
                raise RuntimeError("Review browser evidence differs.")
        if (
            recovered["issues"]
            or recovered["views"] != ["Easy", "Advanced"]
            or recovered["widths"] != [320, 360, 390, 768, 1024, 1440]
            or not recovered["sameBytes"]
            or not recovered["serverRestore"]
        ):
            raise RuntimeError("Incomplete recording recovery evidence.")
        detail.update(
            version=recovered["version"],
            jobs=jobs,
            notes=recovered["notes"],
            actions=recovered["actions"],
            views=recovered["views"],
            widths=recovered["widths"],
            browserRecovery=True,
            studioRecovery=True,
        )
    elif label == "clock":
        detail["frameRates"] = len(
            json.loads((folder / "clock-results.json").read_bytes())["rates"]
        )
    elif use_out:
        data = json.loads((proof / "passed.json").read_bytes())
        if label == "desk_proofs":
            detail["workerChecks"] = data["passed"]
        elif label == "desk_regression":
            detail.update(
                readback=data["passed"],
                leadMs=data["lead"],
                shutdownHeld=data["preserved_shutdown_failure"]
                and data["refused_retry_and_resume"],
                subtitleChecks=data["no_blank_lines"] and data["refused_early_cue"],
            )
        elif label.endswith(("-projects", "-practice")):
            layouts = {}
            for screen, width in data["widths"]:
                layouts.setdefault(screen, set()).add(width)
            if label.endswith("-projects"):
                detail.update(
                    restoredConversion=data["restoredConversion"],
                    fallback=data["fallback"],
                    decodedFrames=data["decoded_frames"],
                    audioSamples=data["audio_samples"],
                )
            detail.update(
                actions=data["actions"],
                screens=sorted(layouts),
                completeWidths=all(
                    {320, 390, 768, 1024, 1420} <= widths for widths in layouts.values()
                ),
                version=data["version"],
                layouts=len(data["widths"]),
                journeys=len(data["events"]),
                errors=len(data["errors"]),
            )
        elif label == "picture_cases":
            normal = data["normal"]
            detail.update(
                verifiedFrames=normal["verifiedFrameIds"],
                reusedNeighbors=bool(normal["revision"]),
                losslessArchive=bool(normal["archive"]),
            )
        elif label == "dialogue_cases":
            detail.update(
                manual=data["mode"] == "manual",
                unresolvedStopped=data["unresolvedStopped"],
                invalidated=data["invalidated"],
                mixedSamples=data["complete"]["samples"],
                placements=len(data["complete"]["placements"]),
            )
        elif label == "picture_alignment":
            detail["modes"] = sorted(data)
            detail["originalFrames"] = sum(
                r["originalBandVerified"] for r in data.values()
            )
            detail["correctedFrames"] = sum(
                r["correctedBandVerified"] for r in data.values()
            )
        elif label == "master_cases":
            detail["outputs"] = [
                k for k in ("picture", "english", "dub") if data[k]["passed"]
            ]
    return detail


def check_views(rows, required):
    automated = {"batch", "episodes", "recipe", "hold", "automated"}
    workspace = {"start", "restored-view", "guide", "project", "library", "backups", "worker", "disc-map"}
    expected = {
        (view, "automated" if name in automated else "workspace" if name in workspace else "manual",
         name, "passed")
        for name in required for view in ("Easy", "Advanced")
    }
    if not rows or len(rows) != len(expected) or set(map(tuple, rows)) != expected:
        raise RuntimeError("Each view must pass each required workflow exactly once.")


def check_evidence(detail):
    label = detail["test"]
    if label.endswith("-review"):
        expected = [
            [view, "manual", task, "passed"]
            for view in ("Easy", "Advanced")
            for task in ("navigate and loop", "filtered keyboard boundaries", "switch while looping")
        ]
        if detail.get("actions") != expected:
            raise RuntimeError("Expected one passing Review journey per action and view.")
    if label == "unit" and (
        not detail["ran"] or detail["skipped"] or detail["expectedFailures"]
    ):
        raise RuntimeError(
            "Release requires passing units without skips or expected failures."
        )
    if label == "desk_proofs":
        required = {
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
        }
        if not required.issubset(detail["workerChecks"]):
            raise RuntimeError("Incomplete worker evidence.")
    if label == "desk_regression" and (
        not detail["readback"]
        or detail["leadMs"] != 200
        or not detail["shutdownHeld"]
        or not detail["subtitleChecks"]
    ):
        raise RuntimeError("Missing shutdown or media regression evidence.")
    if label.endswith(("-practice", "-projects")):
        if (
            detail["errors"]
            or not detail["layouts"]
            or not detail["journeys"]
            or not detail["completeWidths"]
        ):
            raise RuntimeError("Browser checks incomplete.")
        if label.endswith("-practice"):
            required = {
                "practice-start",
                "practice-setup",
                "practice-media",
                "resumed-picture",
                "comparison",
                "detail",
                "practice-english",
                "filtered-cues",
                "cue-editor",
                "practice-delivery",
            }
        else:
            required = {
                "start",
                "restored-view",
                "guide",
                "project",
                "ingest",
                "probe",
                "detail",
                "pending-region",
                "shots",
                "pixels",
                "treatment",
                "speaker-notes",
                "language",
                "delivery",
                "signed-delivery",
                "library",
                "batch",
                "episodes",
                "recipe",
                "hold",
                "automated",
                "backups",
                "worker",
                "disc-map",
                "voice",
                "session-sheet",
                "placement",
                "dry",
            }
            if detail.get("fallback") != [
                [view, "assisted", "manual fallback without providers", "passed"]
                for view in ("Easy", "Advanced")
            ]:
                raise RuntimeError("Missing assisted fallback in one or both views.")
            if (detail["decodedFrames"] != 75 or detail["audioSamples"] != 144000
                    or detail.get("restoredConversion") is not True):
                raise RuntimeError("Incomplete independent media decode.")
        if not required.issubset(detail["screens"]):
            raise RuntimeError("Browser screens missing.")
        check_views(detail.get("actions"), required)
    if label == "clock" and detail["frameRates"] != 6:
        raise RuntimeError("Missing frame clock coverage.")
    if label == "picture_alignment" and (
        detail["modes"] != ["film", "ntsc", "telecine", "telecine30"]
        or detail["originalFrames"] != 344
        or detail["correctedFrames"] != 196
    ):
        raise RuntimeError("Incomplete frame alignment checks.")
    if label == "picture_cases" and (
        detail["verifiedFrames"] != 200
        or not detail["reusedNeighbors"]
        or not detail["losslessArchive"]
    ):
        raise RuntimeError("Missing shot replacement or archive evidence.")
    if label == "dialogue_cases" and (
        not detail["manual"]
        or not detail["unresolvedStopped"]
        or not detail["invalidated"]
        or detail["mixedSamples"] != 441600
        or detail["placements"] != 2
    ):
        raise RuntimeError("Incomplete manual dub checks.")
    if label == "master_cases" and detail["outputs"] != ["picture", "english", "dub"]:
        raise RuntimeError("Missing delivery profile.")
    if label == "profiles":
        profiles = detail["result"]
        if (
            len(profiles["teamProfiles"]) != 2
            or len(profiles["compose"]) != 3
            or len(profiles["kubernetes"]) != 2
            or not profiles["projectsInbox"]
        ):
            raise RuntimeError("Missing deployment profile.")


def check_groups(checks_run, browsers):
    required = {
        "features",
        "unit",
        "clock",
        "series",
        "desk_proofs",
        "desk_regression",
        "picture_alignment",
        "master_cases",
        "picture_cases",
        "dialogue_cases",
        "profiles",
    }
    required.update(
        f"{browser}-{part}"
        for browser in browsers
        for part in ("practice", "projects", "review")
    )
    actual = [check["test"] for check in checks_run]
    if len(actual) != len(set(actual)) or required.difference(actual):
        raise RuntimeError("Release suite contains missing or repeated groups.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--out",
        required=True,
        type=Path,
        help="A new folder under a dedicated scratch location outside the checkout.",
    )
    p.add_argument(
        "--browser",
        choices=["chrome", "msedge"],
        nargs="+",
        default=[],
        help="Installed browsers to exercise.",
    )
    p.add_argument(
        "--profiles",
        action="store_true",
        help="Also check Docker Compose and Kubernetes manifests offline.",
    )
    p.add_argument(
        "--require-clean",
        action="store_true",
        help="Require a clean Git checkout before the first check and at completion.",
    )
    p.add_argument(
        "--suite",
        action="store_true",
        help="Run release checks, including clean Git state, Chrome (or selected browsers), Review recovery and deployment profiles.",
    )
    args = p.parse_args()
    if args.suite:
        args.browser = args.browser or ["chrome"]
        args.require_clean = args.profiles = True
    root = args.out.resolve()
    if (
        not __debug__
        or not root.parent.is_dir()
        or root.parent == Path(root.anchor)
        or root.is_relative_to(APP)
        or root.exists()
        or args.out.is_symlink()
    ):
        p.error(
            "Use normal Python and a new test folder beneath an existing scratch directory outside this checkout."
        )
    root.mkdir()
    report = {
        "format": "restoration-studio-checkout-v1",
        "started": datetime.now(UTC).isoformat(),
        "source": None,
        "requireClean": args.require_clean,
        "suite": args.suite,
        "technicalOnly": True,
        "passed": False,
        "checks": [],
    }
    code = 1
    try:
        report["source"] = source()
        if args.require_clean and (
            report["source"]["clean"] is not True or not report["source"]["commit"]
        ):
            raise RuntimeError(
                "Release checks require a clean Git checkout with an identified commit."
            )
        for label, cmd, output in checks(args.browser, args.profiles, args.suite):
            report["current"] = label
            with TemporaryDirectory(dir=root, prefix=label + "-") as tmp:
                detail = exercise(Path(tmp), label, cmd, output)
                report["checks"].append(detail)
                if args.suite:
                    check_evidence(detail)
        if args.suite:
            report["current"] = "coverage"
            check_groups(report["checks"], args.browser)
        if source() != report["source"]:
            raise RuntimeError(
                "The Git revision or working state changed. Rerun on a fixed revision."
            )
        del report["current"]
        report["passed"] = True
        code = 0
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        print(
            f"Check failed during {report.get('current', 'startup')}. {exc}",
            file=sys.stderr,
        )
    finally:
        report["finished"] = datetime.now(UTC).isoformat()
        with (root / "checkout.json").open("x", encoding="utf-8") as out:
            json.dump(report, out, indent=2, sort_keys=True)
            out.write("\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
