"""Operator-requested trimming of reproducible, published shot segments only."""

from __future__ import annotations
from contextlib import closing
import json
import re
import sqlite3
from .core import Problem, code, digest, fingerprint, ident, read, require, safe


def proven(root):
    """Derive candidates from verified editions. Never adopt files by directory name alone."""
    db = safe(root, "production.sqlite3", file=True)
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)) as con:
        require(
            not con.execute(
                "SELECT 1 FROM jobs WHERE state IN ('running','queued','stopping')"
            ).fetchone(),
            "Finish or cancel all work before trimming the cache.",
        )
        seen = set()
        for (
            job,
            episode,
            raw,
        ) in con.execute("""SELECT id,episode,result FROM jobs WHERE state='done'
            AND kind IN ('sample','render') ORDER BY episode,id"""):
            desc = json.loads(raw)["files"].get("picture.json")
            if not desc:
                continue
            picture = safe(root, "editions", ident(job), "picture.json", file=True)
            require(
                digest(picture) == desc["sha"],
                "A picture record changed. Check the saved edition before clearing any cache.",
            )
            for item in read(picture)["shots"]:
                key = item.get("key")
                if not key or (episode, key) in seen:
                    continue
                require(re.fullmatch("[0-9a-f]{64}", key), "Unexpected shot record.")
                seen.add((episode, key))
                folder = safe(root, "shots", ident(episode), key)
                if not folder.exists():
                    continue
                require(
                    {f.name for f in folder.iterdir()} == {"metrics.json", "shot.h264"},
                    "Unrecognized files in the shot cache. Keep this copy for inspection.",
                )
                files = {}
                for name in ("metrics.json", "shot.h264"):
                    path = safe(folder, name, file=True)
                    files[name] = {"sha": digest(path), "size": path.stat().st_size}
                require(
                    read(folder / "metrics.json")
                    == {k: item[k] for k in ("key", "sha", "metrics")}
                    and files["shot.h264"]["sha"] == item["sha"],
                    "A cached shot changed. Leave the copy in place for inspection.",
                )
                yield episode, key, files


def trim(root, expected=None):
    rows = sorted(proven(root))
    result = dict(
        count=len(rows),
        size=sum(x["size"] for _, _, files in rows for x in files.values()),
        basis=fingerprint(rows),
    )
    if expected is None:
        return result
    require(
        rows and result["basis"] == expected,
        "The reusable shot list changed. Review storage again.",
    )
    removed = 0
    for episode, key, files in rows:
        original = safe(root, "shots", episode, key)
        discard = safe(root, "attempts", "trim-" + code())
        # Detach first. An interrupted trim can never leave a partial shot at a cache key.
        try:
            require(not discard.exists(), "This cleanup is no longer current.")
            original.rename(discard)
            require(
                {p.name for p in discard.iterdir()} == set(files),
                "Keep the unexpected files in the private working directory.",
            )
            for name, meta in files.items():
                path = safe(root, "attempts", discard.name, name, file=True)
                require(
                    digest(path) == meta["sha"], "Keep the changed item for inspection."
                )
            for name in files:
                safe(root, "attempts", discard.name, name, file=True).unlink()
            discard.rmdir()
            removed += 1
        except (OSError, Problem) as exc:
            raise Problem(
                f"Cleared {removed} segments. Cleanup stopped. Check the private working directory before continuing."
            ) from exc
    return result | dict(removed=removed)
