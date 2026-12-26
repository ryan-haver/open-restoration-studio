"""Workspace health from the same database the worker uses. No additional service."""

import shutil
from datetime import UTC, datetime, timedelta

from .core import FREE_RESERVE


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
    recent = maintenance.summary()["recent"]
    backup_ages = [age(item.get("created")) for item in recent]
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
        "latest_local_backup_age_seconds": min(
            (a for a in backup_ages if a >= 0), default=-1
        ),
    }


def prometheus(sample):
    return "".join(
        f"# TYPE studio_{name} gauge\nstudio_{name} {value}\n"
        for name, value in sample.items()
    )
