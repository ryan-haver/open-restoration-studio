"""Restoration Studio. Serve one read-only project and a private review ledger."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import json
import os
import re
import signal
import sqlite3
import sys
import time
import uuid
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

import review_audio
import studio_access

STATIC = Path(__file__).resolve().parent / "web"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
KINDS = ("subtitle", "picture", "audio", "general")
MAX_BYTES = 2 * 1024 * 1024
# The OS MIME registry can lack WebP and WebM, including on Windows.
MEDIA_TYPES = {
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}


def serve_media(path):
    content_type = MEDIA_TYPES[path.suffix.lower()]
    return web.FileResponse(path, headers={"Content-Type": content_type})


def check(value, message):
    if not value:
        raise ValueError(message)


def finite_int(value):
    return type(value) is int


def safe_file(base, name, extensions):
    root = base.resolve(strict=True)
    path = (root / name).resolve(strict=True)
    check(
        path.is_relative_to(root)
        and path.is_file()
        and path.suffix.lower() in extensions,
        "Invalid project asset",
    )
    return path


def file_hash(path):
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def string(value, n, required=False):
    check(
        isinstance(value, str) and len(value) <= n and "\0" not in value, "Invalid text"
    )
    value = value.strip()
    check(not required or value, "Empty field")
    return value


def validate_item(item):
    check(ID.fullmatch(item["key"]) and ID.fullmatch(item["parent"]), "Invalid cut ID")
    check(
        all(finite_int(item[k]) for k in ("start", "stop", "pts", "columns")),
        "Invalid timebase",
    )
    check(
        0 <= item["start"] < item["stop"] and item["pts"] >= 0 and item["columns"] > 0,
        "Invalid interval",
    )
    num, den = item["fps"]
    check(all(finite_int(x) and x > 0 for x in (num, den)), "Invalid frame rate")
    check(1 <= num / den <= 120, "Unsupported frame rate")
    check(
        1 <= len(item["variants"]) <= 9 and item["primary"] in item["variants"],
        "Missing picture",
    )
    check(all(ID.fullmatch(v) for v in item["variants"]), "Invalid version")
    ids = set()
    end = item["pts"]
    for cue in item["rows"]:
        check(
            ID.fullmatch(cue["id"]) and cue["id"] not in ids,
            "Invalid or repeated cue ID",
        )
        check(
            finite_int(cue["in"])
            and finite_int(cue["out"])
            and end <= cue["in"] < cue["out"] <= item["duration"] + 1,
            "Invalid or overlapping cue",
        )
        string(cue["en"], 4096, True)
        ids.add(cue["id"])
        end = cue["out"]
    check(
        item["duration"]
        == item["pts"]
        + (2000 * den * (item["stop"] - item["start"]) + num) // (2 * num),
        "Program duration differs from picture clock",
    )
    for issue in item["issues"]:
        check(
            0 <= issue["example"] < item["stop"] - item["start"],
            "Unreachable picture observation",
        )


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def stamp(path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


class Project:
    def __init__(self, library, mounts, verify=True):
        self.verified = verify
        self.files = {library / "catalog.json": stamp(library / "catalog.json")}
        self.anchors = {}
        self.failed = False
        raw = (library / "catalog.json").read_bytes()
        private = json.loads(raw)
        self.catalog = private["catalog"]
        lib = self.catalog
        check(lib["schema"] == 1 and ID.fullmatch(lib["id"]), "Unsupported catalog")
        self.revision = hashlib.sha256(raw).hexdigest()
        self.items = {}
        self.movies = {}
        self.plates = {}
        roots = {**mounts, "library": library}
        for item in lib["items"]:
            validate_item(item)
            key = item["key"]
            check(key not in self.items, "Duplicate cut")
            slot, name, digest = private["movies"][key]
            path = safe_file(roots[slot], name, (".mp4", ".webm"))
            check(re.fullmatch("[0-9a-f]{64}", digest), "Invalid media digest")
            if verify:
                check(file_hash(path) == digest, "Media changed for " + key)
                if lib["id"] == "cut-" + digest[:20]:
                    proof = private.get("coverage", {}).get(key, {})
                    for scope in ("source", "preview"):
                        info = proof.get(scope, {})
                        check(
                            info.get("pictureEndMs") == item["duration"]
                            and abs(info["endMs"] - item["duration"]) <= 2
                            and 0 <= info["startSamples48k"] < 144000
                            and info["decodedSamples"] > 0
                            and info["rate"] > 0,
                            "Missing or inconsistent audio coverage. Re-import this cut with the current tool.",
                        )
                    check(
                        proof["preview"]["startSamples48k"] == 0
                        and proof["preview"]["rate"] == 48000,
                        "The verified preview must start at file zero",
                    )
            self.files[path] = stamp(path)
            item["binding"] = fingerprint(
                [
                    key,
                    digest,
                    item["start"],
                    item["stop"],
                    item["pts"],
                    item["fps"],
                    item["variants"],
                    private.get("plates", {}).get(key),
                ]
            )
            self.anchors[key] = {
                "cut": item["binding"],
                "cues": {c["id"]: fingerprint(c) for c in item["rows"]},
                "issues": {v["id"]: fingerprint(v) for v in item["issues"]},
            }
            item["cueBindings"] = self.anchors[key]["cues"]
            self.movies[key] = path
            self.items[key] = item
            if item.get("exact"):
                src = private["plates"][key]
                base = roots.get(src["slot"])
                item["exact"] = bool(base and base.is_dir())
                if verify:
                    check(
                        item["exact"], "Required inspection set is missing for " + key
                    )
                if item["exact"]:
                    check(
                        len(src["frames"]) == item["stop"] - item["start"],
                        "Wrong plate count",
                    )
                    self.plates[key] = (base, src)
                    if verify:
                        for row in src["frames"]:
                            check(
                                set(row) == set(item["variants"])
                                and set(row.values()) <= src["digests"].keys(),
                                "Missing plate",
                            )
                        for name, expected in src["digests"].items():
                            plate = safe_file(base, name, (".png", ".webp"))
                            check(
                                file_hash(plate) == expected, "Inspection plate changed"
                            )
                            self.files.setdefault(plate.parent, stamp(plate.parent))
        check(
            self.items and all(t["parent"] in self.items for t in self.items.values()),
            "Missing parent",
        )
        if verify:
            check(
                set(private.get("plates", {})) == set(self.plates),
                "Inconsistent inspection sets",
            )
        check(lib["initial"]["key"] in self.items, "Invalid starting cut")
        self.catalog = {
            **lib,
            "revision": self.revision,
            "items": [
                {
                    k: v
                    for k, v in i.items()
                    if k
                    not in (
                        "marks",
                        "waveform",
                        "rows",
                        "issues",
                        "sources",
                        "cueBindings",
                    )
                }
                | {"cues": len(i["rows"]), "checks": len(i["issues"])}
                for i in self.items.values()
            ],
        }

    def assert_current(self):
        if (
            not self.verified
            or self.failed
            or any(stamp(p) != value for p, value in self.files.items())
        ):
            raise ValueError(
                "Library changed. Verify the mounted edition before continuing."
            )

    def plate(self, key, n, code):
        base, entry = self.plates[key]
        check(0 <= n < len(entry["frames"]), "Invalid frame")
        name = entry["frames"][n][code]
        check(name in entry["digests"], "Unregistered plate")
        path = safe_file(base, name, (".png", ".webp"))
        if file_hash(path) != entry["digests"][name]:
            self.failed = True
            raise ValueError("Plate has changed")
        return path

    def record(self, data):
        check(isinstance(data, dict), "Invalid note")
        item = self.items.get(data.get("key"))
        check(item is not None, "Unknown cut")
        frame = data.get("frame")
        check(
            finite_int(frame) and item["start"] <= frame < item["stop"],
            "Frame outside cut",
        )
        kind = data.get("kind", "general")
        check(kind in KINDS, "Invalid category")
        variant = data.get("variant", item["primary"])
        check(variant in item["variants"], "Unknown version")
        cue = data.get("cue") or ""
        issue = data.get("issue") or ""
        check(not cue or any(c["id"] == cue for c in item["rows"]), "Unknown cue")
        check(
            not issue or any(c["id"] == issue for c in item["issues"]),
            "Unknown observation",
        )
        rec = {
            "key": item["key"],
            "kind": kind,
            "frame": frame,
            "variant": variant,
            "cue": cue,
            "issue": issue,
            "text": string(data.get("text"), 3000, True),
            "author": string(data.get("author", "Reviewer"), 64, True),
            "time": int(time.time() * 1000),
            "state": "open",
        }
        proposal = data.get("proposal")
        if proposal is not None:
            check(
                cue and kind == "subtitle" and isinstance(proposal, dict),
                "Select a subtitle first",
            )
            text = string(proposal["en"], 500, True)
            a, b = proposal["in"], proposal["out"]
            check(
                finite_int(a)
                and finite_int(b)
                and item["start"] <= a < b <= item["stop"],
                "Time outside the edit",
            )
            rec["proposal"] = {"in": a, "out": b, "en": text}
            if "fields" in proposal:
                fields = proposal["fields"]
                check(
                    isinstance(fields, list)
                    and fields
                    and len(set(fields)) == len(fields)
                    and set(fields) <= {"in", "out", "en"},
                    "Invalid edited fields",
                )
                rec["proposal"]["fields"] = fields
        if data.get("mixId"):
            rec["mixId"] = string(data["mixId"], 128, True)
        if data.get("mix"):
            rec["mix"] = string(data["mix"], 180)
        return rec


def anchor(anchors, row):
    entry = anchors[row["key"]]
    cue = entry["cues"][row["cue"]] if row.get("cue") else None
    issue = entry["issues"][row["issue"]] if row.get("issue") else None
    return fingerprint([entry["cut"], cue, issue])


def restored(project, src):
    row = project.record(src)
    identity, rev, status = src["id"], src["rev"], src["state"]
    check(
        re.fullmatch(r"[a-f0-9]{32}", identity) and finite_int(rev) and rev > 0,
        "Invalid history ID or version",
    )
    check(
        status in ("open", "resolved") and (rev > 1 or status == "open"),
        "Invalid decision",
    )
    row.update(id=identity, rev=rev, state=status, time=src["time"])
    if rev > 1:
        row.update(changedBy=string(src["changedBy"], 64, True), changed=src["changed"])
    for name in ("time", "changed"):
        if name in row:
            check(
                finite_int(row[name]) and 0 <= row[name] < 8_640_000_000_000_000,
                "Invalid date",
            )
    check(src == row, "History has unknown or altered fields")
    return row


def original(row):
    return {
        k: v
        for k, v in row.items()
        if k not in {"changed", "changedBy", "rev", "state"}
    }


class Ledger:
    """An append-only event log, scoped to the exact private catalog."""

    def __init__(self, state, revision):
        state.mkdir(exist_ok=True, parents=True)
        self.path = state / "reviews.sqlite3"
        self.revision = revision
        with self.connection() as con:
            review_audio.initialize(con)
            con.execute(
                "CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, project TEXT NOT NULL,"
                " identity TEXT NOT NULL, rev INTEGER NOT NULL, body TEXT NOT NULL,"
                " UNIQUE(project,identity,rev))"
            )
            con.execute("CREATE INDEX IF NOT EXISTS by_project ON events(project,seq)")
            con.execute(
                "CREATE TABLE IF NOT EXISTS editions(revision TEXT PRIMARY KEY, program TEXT NOT NULL, anchors TEXT NOT NULL)"
            )

    def remember(self, project):
        with self.connection() as con:
            con.execute(
                "INSERT OR IGNORE INTO editions VALUES(?,?,?)",
                (self.revision, project.catalog["id"], json.dumps(project.anchors)),
            )

    def editions(self, program):
        with self.connection() as con:
            result = con.execute(
                "SELECT project,count(DISTINCT identity),program FROM events "
                "LEFT JOIN editions ON revision=project WHERE project<>? AND (program=? OR program IS NULL) "
                "GROUP BY project ORDER BY max(seq) DESC",
                (self.revision, program),
            ).fetchall()
        return {
            "earlier": [
                {"revision": rev, "count": n} for rev, n, name in result if name
            ],
            "unlinked": sum(n for _, n, name in result if name is None),
        }

    def export(self, program, revision):
        with self.connection() as con:
            edition = con.execute(
                "SELECT anchors FROM editions WHERE revision=? AND program=?",
                (revision, program),
            ).fetchone()
            check(edition, "Unknown edition")
            anchors = json.loads(edition[0])
            history = [
                json.loads(r[0])
                for r in con.execute(
                    "SELECT body FROM events WHERE project=? ORDER BY seq", (revision,)
                )
            ]
        notes = {n["id"]: n for n in history}
        return {
            "schema": 2,
            "project": program,
            "revision": revision,
            "status": "Review only",
            "history": history,
            "notes": list(notes.values()),
            "anchors": {key: anchor(anchors, n) for key, n in notes.items()},
        }

    def restore(self, project, payload):
        check(
            isinstance(payload, dict)
            and payload.get("project") == project.catalog["id"],
            "Wrong project",
        )
        revision = payload["revision"]
        check(re.fullmatch("[0-9a-f]{64}", revision), "Invalid edition")
        transfer = revision != project.revision
        check(
            not transfer or payload.get("transfer") is True,
            "Transfer requires confirmation",
        )
        rows = payload["events"]
        check(isinstance(rows, list) and 0 < len(rows) <= 500, "Invalid batch")
        report = {"added": 0, "exists": 0, "rejected": []}
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            for index, entry in enumerate(rows):
                try:
                    row = restored(project, entry["row"])
                    if transfer or entry.get("anchor") is not None:
                        check(
                            entry.get("anchor") == anchor(project.anchors, row),
                            "Picture, timing, subtitle or observation changed",
                        )
                    identity, rev = row["id"], row["rev"]
                    values = (self.revision, identity, rev)
                    current = con.execute(
                        "SELECT body FROM events WHERE project=? AND identity=? AND rev=?",
                        values,
                    ).fetchone()
                    if current:
                        check(
                            json.loads(current[0]) == row,
                            "Conflicting decision already exists",
                        )
                        report["exists"] += 1
                        continue
                    if rev > 1:
                        prev = con.execute(
                            "SELECT body FROM events WHERE project=? AND identity=? AND rev=?",
                            (self.revision, identity, rev - 1),
                        ).fetchone()
                        check(
                            prev and original(json.loads(prev[0])) == original(row),
                            "Missing or different preceding event",
                        )
                    con.execute(
                        "INSERT INTO events(project,identity,rev,body) VALUES (?,?,?,?)",
                        (*values, json.dumps(row, ensure_ascii=False)),
                    )
                    report["added"] += 1
                except (KeyError, TypeError, IndexError, ValueError) as exc:
                    reason = (
                        str(exc)
                        if isinstance(exc, ValueError)
                        else "Unknown or incomplete history"
                    )
                    report["rejected"].append({"index": index, "reason": reason})
        return report

    @contextlib.contextmanager
    def connection(self):
        with contextlib.closing(sqlite3.connect(self.path, timeout=5)) as con:
            con.execute("PRAGMA synchronous=FULL")
            with con:
                yield con

    def list(self, history=False):
        with self.connection() as con:
            rows = con.execute(
                "SELECT body FROM events WHERE project=? ORDER BY seq", (self.revision,)
            )
            parsed = [json.loads(row[0]) for row in rows]
        return parsed if history else list({r["id"]: r for r in parsed}.values())

    def add(self, rows):
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            for row in rows:
                row.update(id=uuid.uuid4().hex, rev=1)
                con.execute(
                    "INSERT INTO events(project,identity,rev,body) VALUES (?,?,1,?)",
                    (self.revision, row["id"], json.dumps(row, ensure_ascii=False)),
                )
        return rows

    def update(self, identity, rev, state, author):
        check(state in ("open", "resolved") and finite_int(rev), "Invalid change")
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            current = con.execute(
                "SELECT body FROM events WHERE project=? AND identity=? ORDER BY rev DESC LIMIT 1",
                (self.revision, identity),
            ).fetchone()
            check(current, "Unknown note")
            row = json.loads(current[0])
            if row["rev"] != rev:
                raise web.HTTPConflict(
                    text="This note changed. Refresh to see the latest decision."
                )
            row.update(
                rev=rev + 1,
                state=state,
                changedBy=string(author, 64, True),
                changed=int(time.time() * 1000),
            )
            con.execute(
                "INSERT INTO events(project,identity,rev,body) VALUES (?,?,?,?)",
                (
                    self.revision,
                    identity,
                    row["rev"],
                    json.dumps(row, ensure_ascii=False),
                ),
            )
        return row


WRITES = web.AppKey("inflight", set)
DRAINING = web.AppKey("draining", asyncio.Event)


def application(project, state, hosts, shutdown=None):
    project.assert_current()
    db = Ledger(state, project.revision)
    db.remember(project)
    allowed = {h.lower() for h in hosts}
    shared = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",
        "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
        "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
    }

    @web.middleware
    async def guard(req, handler):
        try:
            if req.path not in ("/healthz", "/readyz"):
                check_host = urlsplit("//" + req.host).hostname
                navigation = (
                    req.method == "GET"
                    and req.path == "/"
                    and req.headers.get("Sec-Fetch-Mode") == "navigate"
                    and req.headers.get("Sec-Fetch-Dest") == "document"
                )
                if check_host not in allowed or (
                    req.headers.get("Sec-Fetch-Site") == "cross-site" and not navigation
                ):
                    raise web.HTTPForbidden()
                if req.method not in ("HEAD", "GET"):
                    if (
                        req.content_type != (
                            "application/octet-stream" if "save" in req.match_info
                            else "application/json"
                        )
                        or req.headers.get("X-Review-Revision") != project.revision
                    ):
                        raise web.HTTPConflict(
                            text="Reload the project before writing notes."
                        )
                    if req.headers.get("Origin") not in (
                        f"http://{req.host}",
                        f"https://{req.host}",
                    ):
                        raise web.HTTPForbidden()
                    if req.path != "/api/quit":
                        try:
                            await asyncio.to_thread(project.assert_current)
                        except (OSError, ValueError):
                            raise web.HTTPServiceUnavailable(
                                text="Mounted media changed. Keep this draft and recheck the library."
                            ) from None
            res = await handler(req)
        except (ValueError, TypeError, KeyError, IndexError):
            raise web.HTTPBadRequest(
                text="This review entry does not match the current cut."
            ) from None
        except sqlite3.Error:
            raise web.HTTPServiceUnavailable(
                text="Review storage unavailable. Keep a copy and retry."
            ) from None
        for k, value in shared.items():
            res.headers[k] = value
        return res

    @web.middleware
    async def observe(req, handler):
        if req.app[DRAINING].is_set():
            raise web.HTTPServiceUnavailable(
                text="Studio is stopping. Retry on the selected edition."
            )
        if req.method in ("HEAD", "GET"):
            return await handler(req)
        task = asyncio.current_task()
        req.app[WRITES].add(task)
        try:
            return await handler(req)
        finally:
            req.app[WRITES].discard(task)

    app = web.Application(middlewares=[studio_access.middleware(), observe, guard], client_max_size=MAX_BYTES)
    app[WRITES] = set()
    app[DRAINING] = asyncio.Event()
    routes = web.RouteTableDef()

    @routes.get("/healthz")
    async def health(req):
        return web.json_response({"ok": True})

    def preflight():
        project.assert_current()
        if (
            not os.access(state, os.W_OK)
            or not db.path.is_file()
            or not os.access(db.path, os.W_OK)
        ):
            raise ValueError("Review store unavailable")
        with db.connection() as c:
            c.execute("PRAGMA busy_timeout=800")
            c.execute("BEGIN IMMEDIATE")
            c.execute("UPDATE events SET rev=rev WHERE 0")
            c.rollback()

    @routes.get("/readyz")
    async def ready(req):
        try:
            await asyncio.to_thread(preflight)
        except (OSError, ValueError, sqlite3.Error):
            raise web.HTTPServiceUnavailable(
                text="Check the mounted library and review storage."
            ) from None
        return web.json_response(
            {
                "ok": True,
                "build": os.getenv("STUDIO_BUILD", "desktop"),
                "revision": project.revision,
            }
        )

    @routes.get("/api/catalog")
    async def overview(req):
        editions = await asyncio.to_thread(db.editions, project.catalog["id"])
        return web.json_response(
            {
                **project.catalog,
                **editions,
                "desktop": shutdown is not None,
                "build": os.getenv("STUDIO_BUILD", "desktop"),
                "protocol": 2,
                **studio_access.capabilities(),
            }
        )

    @routes.get("/api/backup")
    async def backup(req):
        data = await asyncio.to_thread(
            db.export,
            project.catalog["id"],
            req.query.get("revision", project.revision),
        )
        return web.json_response(data)

    @routes.post("/api/notes/restore")
    async def restore(req):
        result = await asyncio.to_thread(db.restore, project, await req.json())
        return web.json_response(result)

    if shutdown is not None:

        @routes.post("/api/quit")
        async def quit_desktop(req):
            if req.remote != "127.0.0.1":
                raise web.HTTPForbidden()
            asyncio.get_running_loop().call_later(0.3, shutdown.set)
            return web.json_response({"closed": True})

    @routes.get("/api/item/{cut}")
    async def item(req):
        row = project.items.get(req.match_info["cut"])
        if not row:
            raise web.HTTPNotFound()
        return web.json_response(row)

    @routes.get("/api/media/{cut}")
    async def stream(req):
        path = project.movies.get(req.match_info["cut"])
        if not path:
            raise web.HTTPNotFound()
        try:
            if (
                project.failed
                or await asyncio.to_thread(stamp, path) != project.files[path]
            ):
                raise web.HTTPServiceUnavailable(text="The mounted movie changed.")
        except OSError:
            raise web.HTTPServiceUnavailable(text="The mounted movie is missing.") from None
        return serve_media(path)

    @routes.get("/api/frame/{cut}/{n}/{v}")
    async def picture(req):
        info = req.match_info
        try:
            path = await asyncio.to_thread(
                project.plate, info["cut"], int(info["n"]), info["v"]
            )
        except (ValueError, KeyError, IndexError, OSError):
            raise web.HTTPNotFound() from None
        return serve_media(path)

    @routes.get("/api/notes")
    async def notes(req):
        return web.json_response(
            await asyncio.to_thread(db.list, req.query.get("history") == "1")
        )

    @routes.post("/api/notes")
    async def add(req):
        rows = await req.json()
        check(isinstance(rows, list) and 0 < len(rows) <= 500, "Invalid batch")
        records = [project.record(studio_access.authored(x)) for x in rows]
        return web.json_response(await asyncio.to_thread(db.add, records), status=201)

    @routes.post("/api/notes/{identity}")
    async def resolve(req):
        body = await req.json()
        check(isinstance(body, dict), "Invalid change")
        result = await asyncio.to_thread(
            db.update,
            req.match_info["identity"],
            body["rev"],
            body["state"],
            req[studio_access.ACTOR] if studio_access.ACTOR in req else body["author"],
        )
        return web.json_response(result)

    @routes.get("/")
    @routes.get("/{filename}")
    async def assets(req):
        name = req.match_info.get("filename", "index.html")
        if (
            not re.fullmatch(r"[a-z0-9-]+\.(js|css|svg|html)", name)
            or not (STATIC / name).is_file()
        ):
            raise web.HTTPNotFound()
        response = web.FileResponse(STATIC / name)
        if name.endswith(".js"):
            response.content_type = "application/javascript"
        return response

    async def audio_edition(req):
        return project, db

    review_audio.register(routes, "", audio_edition)
    app.add_routes(routes)
    return app


def windows_disconnect(loop, context):
    # A rapid seek can reset a superseded range while Proactor shuts it down.
    # Only this transport-shutdown callback is expected. Log every other failure.
    failure = context.get("exception")
    if (
        isinstance(failure, ConnectionResetError)
        and getattr(failure, "winerror", None) == 10054
        and "_ProactorBasePipeTransport._call_connection_lost"
        in str(context.get("handle", ""))
    ):
        return
    loop.default_exception_handler(context)


async def serve(project, args):
    if sys.platform == "win32":
        asyncio.get_running_loop().set_exception_handler(windows_disconnect)
    bind, port, launch = args.bind, args.port, args.open
    closed = asyncio.Event()
    stop = closed if args.desktop and bind == "127.0.0.1" else None
    app = application(project, args.state, args.allowed_host, stop)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=6)
    loop = asyncio.get_running_loop()
    if os.name == "posix":
        loop.add_signal_handler(signal.SIGTERM, closed.set)
    await runner.setup()
    try:
        site = web.TCPSite(runner, bind, port)
        await site.start()
        print(
            f"Restoration Studio ready on port {port}. Press Ctrl+C to close.",
            flush=True,
        )
        if launch and bind == "127.0.0.1":
            webbrowser.open(f"http://127.0.0.1:{port}/")
        if args.max_runtime:
            loop.call_later(
                max(0, args.max_runtime - (time.monotonic() - args.started)), closed.set
            )
        await closed.wait()
        # aiohttp pre_shutdown stops parsing even accepted request bodies.
        # Let active writes consume their last bytes before connection cleanup.
        app[DRAINING].set()
        await site.stop()
        if app[WRITES]:
            _, pending = await asyncio.wait(tuple(app[WRITES]), timeout=7)
            if pending:
                print(
                    "A review write exceeded the shutdown window. Recheck history.",
                    flush=True,
                )
    finally:
        if os.name == "posix":
            loop.remove_signal_handler(signal.SIGTERM)
        await runner.cleanup()


def media_mounts(library, outputs):
    base = library / "sources" if (library / "sources").is_dir() else outputs
    return {
        "clips": base / "clips",
        "plates": base / "plates",
    }


def snapshot(source, target):
    """Take a consistent SQLite copy, never overwrite a ledger or earlier backup."""
    source = source.resolve(strict=True)
    check(source.is_file(), "Missing ledger")
    target.parent.mkdir(parents=True, exist_ok=True)
    check(
        not any(
            Path(str(target) + suffix).exists()
            for suffix in ("-wal", "-shm", "-journal")
        ),
        "Use a clean recovery location",
    )
    with contextlib.closing(
        sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
    ) as src:
        # Pin the input snapshot while computing and checking the independent copy.
        src.execute("BEGIN")

        def evidence(con):
            check(
                con.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
                "Invalid review database",
            )
            digest = hashlib.sha256()
            count = 0
            for event in con.execute(
                "SELECT seq,project,identity,rev,body FROM events ORDER BY seq"
            ):
                digest.update(json.dumps(event).encode())
                count += 1
            if con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='editions'"
            ).fetchone():
                for edition in con.execute(
                    "SELECT revision,program,anchors FROM editions ORDER BY revision"
                ):
                    digest.update(json.dumps(edition).encode())
            digest.update(review_audio.audit(con).encode())
            return count, digest.hexdigest()

        before = evidence(src)
        with target.open("xb"):
            pass
        with contextlib.closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            check(evidence(dst) == before, "Review history comparison failed")
        print(
            json.dumps(
                {"events": before[0], "history": before[1], "file": file_hash(target)}
            )
        )
        return before


def main():
    args = argparse.ArgumentParser(description=__doc__)
    base = Path(__file__).resolve().parent.parent
    args.add_argument("--library", type=Path, default=base / "library")
    args.add_argument("--state", type=Path, default=base / "work")
    args.add_argument("--outputs", type=Path, default=base.parent)
    args.add_argument("--bind", default="127.0.0.1")
    args.add_argument("--port", type=int, default=8776)
    args.add_argument(
        "--allowed-host", action="append", default=["localhost", "127.0.0.1", "::1"]
    )
    args.add_argument("--open", action="store_true")
    args.add_argument(
        "--desktop",
        action="store_true",
        help="Offer Quit on a loopback-only workstation",
    )
    args.add_argument(
        "--verify", action="store_true", help="Hash all project media, then exit"
    )
    actions = args.add_mutually_exclusive_group()
    actions.add_argument(
        "--backup", type=Path, help="Save a checked ledger backup to a new file"
    )
    actions.add_argument(
        "--restore", type=Path, help="Restore a checked copy into unused state"
    )
    args.add_argument(
        "--wait-for-library",
        type=int,
        default=0,
        help="Wait up to N seconds for catalog.json",
    )
    args.add_argument(
        "--max-runtime",
        type=int,
        default=0,
        help="Bound a temporary session in seconds",
    )
    a = args.parse_args()
    a.started = time.monotonic()
    check(a.wait_for_library >= 0 and a.max_runtime >= 0, "Invalid time limit")
    sources = media_mounts(a.library, a.outputs)
    expected = os.getenv("STUDIO_EXPECT_BUILD")
    if expected and os.getenv("STUDIO_BUILD") != expected:
        sys.exit("Studio image differs from the selected build.")
    for h in os.getenv("STUDIO_ALLOWED_HOSTS", "").split(","):
        if h.strip():
            a.allowed_host.append(h.strip().strip("[]"))
    if a.backup or a.restore:
        target = a.backup or a.state / "reviews.sqlite3"
        check(
            all(
                not target.resolve().is_relative_to(p.resolve())
                for p in (a.library, *sources.values())
            ),
            "Keep ledger copies outside media",
        )
        snapshot(a.restore or a.state / "reviews.sqlite3", target)
        return
    if a.wait_for_library:
        while (
            not (a.library / "catalog.json").is_file()
            and time.monotonic() - a.started < a.wait_for_library
        ):
            time.sleep(0.1)
        sources = media_mounts(a.library, a.outputs)
    project = Project(a.library, sources, verify=True)
    selected = os.getenv("STUDIO_EXPECT_CATALOG")
    if selected and project.revision != selected:
        sys.exit("The mounted catalog differs from the selected edition.")
    if a.verify:
        print(
            f"Verified {len(project.movies)} movies, {len(project.plates)} inspection sets and the cue clocks."
        )
        return
    for root in [a.library, *sources.values()]:
        check(
            not a.state.resolve().is_relative_to(root.resolve()),
            "Write state outside read-only media",
        )
    if a.open and a.desktop and a.bind == "127.0.0.1":
        from urllib.request import urlopen

        target = f"http://127.0.0.1:{a.port}/"
        try:
            with urlopen(target + "api/catalog", timeout=2) as response:
                current = json.load(response)
            if (
                current.get("revision") == project.revision
                and current.get("desktop")
                and current.get("protocol") == 2
            ):
                webbrowser.open(target)
                return
            sys.exit(
                "A different project already uses this port. Close it or choose --port."
            )
        except (OSError, ValueError):
            pass
    asyncio.run(serve(project, a))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        if exc.errno in (98, 10048):
            sys.exit(
                "The studio port is in use. Open your current studio or choose a different --port."
            )
        raise
