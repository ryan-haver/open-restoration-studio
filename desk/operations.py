"""Workspace health from the same database the worker uses. No additional service."""

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

from .core import FREE_RESERVE, now


def event(kind, **fields):
    """Explicit fields only. Never forward operator text, child stderr or paths."""
    if os.environ.get("STUDIO_EVENTS") == "1":
        try:
            print(
                json.dumps({"time": now(), "event": kind, **fields}),
                file=sys.stderr,
                flush=True,
            )
        except OSError:
            pass


def gpu_used():
    """Device-wide observation, deliberately independent of model imports."""
    try:
        raw = subprocess.check_output(
            [
                "nvidia-smi",
                "--id=0",
                "--query-gpu=memory.used",
                "--format=csv,noheader,nounits",
            ],
            timeout=2,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return int(raw.strip()) * 1024 * 1024
    except (ValueError, OSError, subprocess.SubprocessError):
        return -1


def audit(store, after):
    """An administrator can copy a bounded page to independent private storage."""
    rows = store.sql(
        "SELECT d.seq,d.episode,e.project,d.rev,d.at,d.event,d.receipt "
        "FROM decisions d JOIN episodes e ON d.episode=e.id WHERE d.seq>? ORDER BY d.seq LIMIT 201",
        after,
    ).fetchall()
    records = []
    for row in rows[:200]:
        receipt = json.loads(row["receipt"])
        fields = receipt if isinstance(receipt, dict) else {}
        records.append(
            {
                "sequence": row["seq"],
                "episode": row["episode"],
                "project": row["project"],
                "revision": row["rev"],
                "time": row["at"],
                "event": row["event"],
                "actor": fields.get("_actor"),
                "transition": fields.get("_transition"),
                "master": fields.get("file") if row["event"] == "release" else None,
            }
        )
    return {
        "format": "studio-audit-v1",
        "events": records,
        "more": len(rows) > 200,
        "next": records[-1]["sequence"] if records else after,
    }


def measure(store, runner, maintenance):
    now = datetime.now(UTC)

    def age(timestamp):
        if not timestamp:
            return -1
        try:
            return max(
                0, int((now - datetime.fromisoformat(timestamp)).total_seconds())
            )
        except (ValueError, TypeError, OverflowError):
            return -1

    counts = {s: 0 for s in ("queued", "running", "stopping")}
    for row in store.sql(
        "SELECT state,COUNT(*) FROM jobs WHERE state IN ('queued','running','stopping') GROUP BY state"
    ):
        counts[row[0]] = row[1]
    first = store.sql("SELECT MIN(queued) FROM jobs WHERE state='queued'").fetchone()[0]
    since = (now - timedelta(hours=24)).isoformat(timespec="milliseconds")
    failures = store.sql(
        "SELECT COUNT(*) FROM jobs WHERE state IN ('failed','interrupted') AND ended>=?",
        since,
    ).fetchone()[0]
    summary = maintenance.summary()
    recent = summary["recent"]
    last_progress = getattr(runner, "last_progress", None)
    completed = store.sql(
        "SELECT COUNT(*) FROM jobs WHERE state='done' AND ended>=?", since
    ).fetchone()[0]
    revoked = store.sql(
        "SELECT COUNT(*) FROM decisions WHERE at>=? AND json_extract(receipt,'$._transition.revoked') IS NOT NULL",
        since,
    ).fetchone()[0]
    backup_ages = [age(item.get("created")) for item in recent if not item.get("project")]
    return {
        "worker_up": int(not (runner.fault or runner.stopping or runner.task.done())),
        "queue_held": int(bool(store.paused() or store.hold())),
        "queued_jobs": counts["queued"],
        "active_jobs": counts["running"] + counts["stopping"],
        "oldest_wait_seconds": age(first) if counts["queued"] else 0,
        "failed_or_interrupted_jobs_24h": failures,
        "working_bytes_available": max(
            0, shutil.disk_usage(store.root).free - FREE_RESERVE
        ),
        "backup_busy": int(maintenance.busy),
        "backup_failed": int(bool((summary["current"] or {}).get("failed"))),
        "completed_jobs_24h": completed,
        "revoked_releases_24h": revoked,
        "seconds_since_progress": max(0, int(time.monotonic() - last_progress))
        if (counts["running"] or counts["stopping"]) and last_progress is not None
        else 0,
        "gpu_sampled_peak_bytes": getattr(runner, "gpu_peak", -1),
        "latest_local_backup_age_seconds": min(
            (a for a in backup_ages if a >= 0), default=-1
        ),
    }


def prometheus(sample):
    return "".join(
        f"# TYPE studio_{name} gauge\nstudio_{name} {value}\n"
        for name, value in sample.items()
    )
