"""Resumable, explicit Review audio saves in the edition's existing SQLite ledger."""

import asyncio
import hashlib
import json
import re
import shutil
import time

from aiohttp import web

from studio_access import ACTOR

BLOCK = 1024 * 1024
LIMIT = 1024 * BLOCK
HEX = re.compile("[0-9a-f]{64}")


def require(ok):
    if not ok:
        raise ValueError("Invalid or incomplete audio backup")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def initialize(con):
    con.execute(
        """CREATE TABLE IF NOT EXISTS voice_saves(
        revision TEXT, cut TEXT, id TEXT, size INTEGER, hashes TEXT,
        created INTEGER, author TEXT, tracks INTEGER,
        PRIMARY KEY(revision,cut,id))"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS voice_blocks(
        revision TEXT, cut TEXT, hash TEXT, data BLOB,
        PRIMARY KEY(revision,cut,hash))"""
    )


def manifest(size, hashes):
    require(type(size) is int and 8 < size <= LIMIT)
    require(isinstance(hashes, list) and len(hashes) == (size + BLOCK - 1) // BLOCK)
    require(all(isinstance(h, str) and HEX.fullmatch(h) for h in hashes))
    return sha((str(size) + ":" + "".join(hashes)).encode())


def read_block(con, scope, key):
    row = con.execute(
        "SELECT data FROM voice_blocks WHERE revision=? AND cut=? AND hash=?",
        (*scope, key),
    ).fetchone()
    require(row and sha(row[0]) == key)
    return row[0]


def validate(con, scope, size, hashes, project):
    # Read back in bounded chunks. Check both transport hashes and the original
    # recording hashes in the portable RSV2 sheet before making this save visible.
    blocks = iter(hashes)
    buf = bytearray()
    consumed = 0

    def take(n):
        nonlocal consumed
        require(0 <= n <= size - consumed)
        while len(buf) < n:
            key = next(blocks, None)
            require(key)
            buf.extend(read_block(con, scope, key))
        out = buf[:n]
        del buf[:n]
        consumed += n
        return out

    prefix = take(8)
    length = int.from_bytes(prefix[4:], "little")
    require(prefix[:4] == b"RSV2" and 0 < length <= 16 * BLOCK)
    sheet = json.loads(take(length))
    require(isinstance(sheet, dict))
    item = project.items[scope[1]]
    require(
        sheet.get("schema") == 2
        and sheet.get("project") == project.catalog["id"]
        and sheet.get("revision") == scope[0]
        and sheet.get("key") == scope[1]
        and sheet.get("binding") == item["binding"]
        and sheet.get("durationMs") == item["duration"]
        and sheet.get("firstPictureMs") == item["pts"]
    )
    tracks = sheet["tracks"]
    require(isinstance(tracks, list) and 0 < len(tracks) <= 10000)
    seen = set()
    cues = {r["id"]: r for r in item["rows"]}
    for track in tracks:
        require(isinstance(track, dict))
        uid = track["id"]
        require(isinstance(uid, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", uid))
        require(uid not in seen and uid not in {"studio", "original"})
        seen.add(uid)
        require(
            track["kind"] in ("take", "mix")
            and isinstance(track["name"], str)
            and len(track["name"]) <= 96
            and isinstance(track["actor"], str)
            and len(track["actor"]) <= 64
            and type(track["gain"]) in (int, float)
            and 0 <= track["gain"] <= 1
            and type(track["offset"]) is int
            and track["offset"] <= item["duration"]
            and track["offset"] >= (-max(60000, item["duration"])
                                    if track["kind"] == "take" else -item["duration"])
            and type(track["created"]) is int
            and type(track["enabled"]) is bool
        )
        if track["kind"] == "take":
            cue = cues[track["cue"]]
            require(track["at"] == cue["in"] and track["out"] == cue["out"])
            require(track.get("cueBinding") == item["cueBindings"][track["cue"]])
        else:
            require(
                not track.get("cue")
                and track["at"] == track["out"] == 0
                and not track["enabled"]
            )
        count = track["bytes"]
        require(type(count) is int and 0 < count <= size - consumed)
        require(
            [
                sha(take(min(count - start, 4 * BLOCK)))
                for start in range(0, count, 4 * BLOCK)
            ]
            == track["sha256_4MiB"]
        )
    require(consumed == size and not buf and next(blocks, None) is None)
    return len(tracks)


def audit(con):
    """Include voice data in ledger verification, including older ledgers without audio."""
    if not con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_saves'"
    ).fetchone():
        return ""
    digest = hashlib.sha256()
    for row in con.execute(
        "SELECT revision,cut,id,size,hashes,created,author,tracks FROM voice_saves ORDER BY revision,cut,id"
    ):
        rev, cut, key, size, encoded, _, _, count = row
        hashes = json.loads(encoded)
        require(manifest(size, hashes) == key)
        digest.update(json.dumps(row).encode())
        if count:
            for i, h in enumerate(hashes):
                require(
                    len(read_block(con, (rev, cut), h)) == min(BLOCK, size - i * BLOCK)
                )
    return digest.hexdigest()


def process(project, db, cut, op, data=None, key=None, part=None, author=""):
    if cut not in project.items:
        raise web.HTTPNotFound()
    scope = (project.revision, cut)
    where = " WHERE revision=? AND cut=?"
    with db.connection() as c:
        if op == "list":
            rows = c.execute(
                "SELECT id,size,created,tracks,author,hashes FROM voice_saves"
                + where
                + " AND tracks>0 ORDER BY created DESC,rowid DESC LIMIT 25",
                scope,
            )
            return [
                {
                    "id": k,
                    "bytes": s,
                    "created": t,
                    "tracks": n,
                    "author": a,
                    "hashes": json.loads(h),
                }
                for k, s, t, n, a, h in rows
            ]
        if op in ("start", "finish"):
            size, hashes = data["bytes"], data["hashes"]
            key = manifest(size, hashes)
        if op in ("write", "start"):
            c.execute("BEGIN IMMEDIATE")
        if op == "start":
            c.execute(
                "INSERT OR IGNORE INTO voice_saves VALUES (?,?,?,?,?,?,?,0)",
                (*scope, key, size, json.dumps(hashes), int(time.time()), author),
            )
        row = c.execute(
            "SELECT size,hashes,tracks FROM voice_saves" + where + " AND id=?",
            (*scope, key),
        ).fetchone()
        require(row)
        size, hashes, done = row[0], json.loads(row[1]), row[2]
        require(manifest(size, hashes) == key)
        if op == "start":
            missing = [
                i
                for i, h in enumerate(hashes)
                if not c.execute(
                    "SELECT 1 FROM voice_blocks" + where + " AND hash=?", (*scope, h)
                ).fetchone()
            ]
            return {"id": key, "missing": missing}
        if op == "finish":
            count = validate(c, scope, size, hashes, project)
            if not done:
                c.execute(
                    "UPDATE voice_saves SET tracks=?,created=?,author=?"
                    + where
                    + " AND id=? AND tracks=0",
                    (count, int(time.time()), author, *scope, key),
                )
            return {"id": key, "tracks": count}
        require(0 <= part < len(hashes))
        h = hashes[part]
        if op == "read":
            require(done)
            return read_block(c, scope, h)
        require(op == "write" and not done)
        require(len(data) == min(BLOCK, size - part * BLOCK) and sha(data) == h)
        if shutil.disk_usage(db.path.parent).free < 512 * BLOCK + len(data) * 3:
            raise web.HTTPInsufficientStorage(text="Free space before saving audio.")
        c.execute(
            "INSERT OR IGNORE INTO voice_blocks VALUES(?,?,?,?)", (*scope, h, data)
        )
        return {"saved": part}


def register(routes, prefix, lookup):
    path = prefix + "/api/audio/{cut}"
    segment = path + "/{save}/{part}"

    @routes.get(path)
    @routes.post(path)
    @routes.get(segment, allow_head=False)
    @routes.post(segment)
    async def audio(req):
        project, db = await lookup(req)
        if req.headers.get("X-Review-Revision") != project.revision:
            raise web.HTTPConflict(text="Reload this edition.")
        key = req.match_info.get("save")
        write = req.method == "POST"
        data = part = None
        if key is not None:
            part = int(req.match_info["part"])
            op = "write" if write else "read"
            if write:
                if (
                    req.content_type != "application/octet-stream"
                    or not 0 < (req.content_length or 0) <= BLOCK
                ):
                    raise web.HTTPBadRequest(text="Check the audio chunk.")
                data = await req.read()
        elif write:
            data = await req.json()
            op = data["op"]
            require(op in ("start", "finish"))
        else:
            op = "list"
        result = await asyncio.to_thread(
            process,
            project,
            db,
            req.match_info["cut"],
            op,
            data,
            key,
            part,
            req.get(ACTOR, "Local"),
        )
        if op == "read":
            return web.Response(body=result, content_type="application/octet-stream")
        return web.json_response(result)
