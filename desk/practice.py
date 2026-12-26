"""Reproducible local sync chart for the optional Manual walkthrough."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import MIB, code, encode, require, safe, space
from .media import ff, info

CUES = b"""1
00:00:00,400 --> 00:00:01,800
The square moves right.

2
00:00:02,400 --> 00:00:03,800
The square moves left.

3
00:00:04,400 --> 00:00:05,800
The square moves right.
"""
LIMIT = 4 * MIB


def build(root):
    """Fixed 4:3, three 50-frame ranges and three 20 ms sync clicks.

    The box advances every two frames. The flash and click coincide with each
    caption start. This is a timing exercise, not a model quality benchmark.
    """
    space(root, LIMIT * 2)
    with TemporaryDirectory(dir=safe(root, "receiving"), prefix="practice-") as folder:
        dest = Path(folder) / "timing.mkv"
        chart = (
            "color=c=0x11213f:s=320x240:r=25:d=6,"
            "drawbox=c=0xf3d9a4:t=fill:enable='between(n,50,99)',"
            "drawbox=c=0x401937:t=fill:enable='gte(n,100)',"
            "drawbox=x=16:y=91:w=288:h=58:c=0x203148:t=fill,"
            "drawbox=x=16:y=91:w=288:h=58:c=0x78dbc0:t=1,"
            "drawbox=x=159:y=72:w=2:h=96:c=0x52bfad:t=fill,"
            "drawbox=x=16:y=29:w=288:h=24:c=0x66d7be:t=1,"
            "drawbox=x=16:y=29:w=288:h=24:c=white:t=fill:enable='between(mod(n,50),10,12)'"
        )
        # One, two or three fine landmarks denote the shot number.
        for i in range(3):
            chart += f",drawbox=x={27 + i * 22}:y=186:w=14:h=14:c=0x66d7be:t=2:enable='gte(n,{i * 50})'"
        ff(
            "-f",
            "lavfi",
            "-i",
            chart,
            "-f",
            "lavfi",
            "-i",
            "color=0xf69c49:s=20x20:r=25:d=6",
            "-f",
            "lavfi",
            "-i",
            "sine=f=1000:r=48000:d=0.02,afade=t=out:st=0:d=0.02,adelay=400,"
            "apad=whole_len=96000,atrim=end_sample=96000,aloop=loop=2:size=96000",
            "-filter_complex",
            "[0:v][1:v]overlay=x='if(between(n,51,100),270,30)"
            "+if(between(n,51,100),-1,1)*10*floor(mod(n-1,50)/2)':y=110:shortest=1[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
            "-map_metadata",
            "-1",
            "-t",
            "6",
            "-fs",
            str(LIMIT),
            "-c:v",
            "ffv1",
            "-threads:v",
            "1",
            "-c:a",
            "pcm_s16le",
            dest,
            timeout=18,
            why="Sample creation needs local FFmpeg test sources, overlay and FFV1. You can still use a local movie.",
        )
        require(0 < dest.stat().st_size < LIMIT, "Check the practice file size.")
        meta = info(["-i", dest])
        require(
            meta["duration"] == 6000 and meta["fps"] == [25, 1],
            "Practice clock mismatch.",
        )
        return dest.read_bytes()


def existing(store):
    row = store.sql("SELECT value FROM settings WHERE id='practice-v1'").fetchone()
    if row:
        ep = store.get(row[0])
        if ep.get("practice", {}).get("source") == ep["draft"]["source"]:
            return ep
    return None


def create(store, clip):
    """Publish both generated assets and the visible project as one database change."""
    prior = existing(store)
    if prior:
        return prior
    require(0 < len(clip) < LIMIT, "No usable sample was generated.")
    space(store.root, len(clip) + len(CUES))
    created = []
    try:
        with store.db:
            project = store._insert_project(
                dict(
                    name="Practice · Timing and detail",
                    mode="manual",
                    language="Sync signals",
                    goal="english",
                )
            )
            ep = store._insert_episode(
                project["id"], dict(name="Three shots · Practice")
            )
            ep["practice"] = {}
            for role, ext, data in [
                ("source", ".mkv", clip),
                ("english", ".srt", CUES),
            ]:
                key = code()
                path = safe(store.root, "assets", key + ext)
                with path.open("xb") as out:
                    created.append(path)
                    out.write(data)
                    out.flush()
                    os.fsync(out.fileno())
                asset = dict(
                    id=key,
                    role=role,
                    name="Timing chart" + ext,
                    file=path.name,
                    sha=hashlib.sha256(data).hexdigest(),
                    size=len(data),
                    episode=ep["id"],
                )
                store.sql(
                    "INSERT INTO assets VALUES(?,?,?)", key, ep["id"], encode(asset)
                )
                ep["practice"][role] = key
            ep["draft"].update(source=ep["practice"]["source"])
            store.update(ep, "created practice clip", ep["practice"])
            store.sql(
                "INSERT OR REPLACE INTO settings VALUES('practice-v1',?)", ep["id"]
            )
        return ep
    except BaseException:
        # Undo only files this request exclusively created before a failed transaction.
        for path in created:
            path.unlink(missing_ok=True)
        raise
