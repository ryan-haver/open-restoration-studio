"""Single writer maintenance gate for private, consistent backups and inbox batches."""

from __future__ import annotations
import asyncio
from aiohttp import web
from . import backup, routing, reuse, operations
from .core import (
    Conflict,
    Problem,
    code,
    ident,
    read,
    record,
    require,
    safe,
    require_file,
)
from .intake import inventory, pick


class Maintenance:
    def __init__(self, st, inbox):
        self.st = st
        self.inbox = inbox
        self.target = safe(st.root, "backups")
        self.target.mkdir(exist_ok=True)
        self.task = None
        self.housekeeping = None
        self.state = None

    @property
    def busy(self):
        return any(
            t is not None and not t.done() for t in (self.task, self.housekeeping)
        )

    def summary(self):
        recent = []
        for entry in sorted(
            self.target.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True
        ):
            try:
                doc = read(safe(self.target, entry.name, file=True))
                if len(recent) >= 12 and doc.get("project"):
                    continue
                key = ident(entry.stem)
                if (
                    safe(self.target, key + ".zip", file=True).stat().st_size
                    == doc["size"]
                ):
                    recent.append(
                        dict(
                            id=key,
                            created=doc["created"],
                            entries=doc["entries"],
                            size=doc["size"],
                            sha256=doc["sha256"],
                            project=doc.get("project"),
                        )
                    )
                    if len(recent) >= 12 and any(not r["project"] for r in recent):
                        break
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return dict(current=self.state, busy=self.busy, recent=recent)

    def update(self, done, total):
        self.state = dict(
            done=done,
            total=total,
            message="Checking every entry"
            if done == total
            else "Copying workspace and source media",
        )

    async def run(self, key, project=None):
        loop = asyncio.get_running_loop()

        def notify(i, total):
            loop.call_soon_threadsafe(self.update, i, total)

        try:
            receipt = await asyncio.to_thread(
                backup.create,
                self.st.root,
                self.inbox,
                safe(self.target, key + ".zip"),
                notify,
                project,
            )
            record(safe(self.target, key + ".json"), receipt)
            operations.event("backup_verified", trace=key, size=receipt["size"])
            self.state = dict(
                message="Backup verified. Save it on an independent disk.", id=key
            )
        except Exception as exc:
            msg = (
                str(exc)
                if isinstance(exc, Problem)
                else "Backup stopped. Check storage and referenced media, then start a new copy."
            )
            self.state = dict(message=msg, failed=True)
            operations.event("backup_failed", trace=key)

    async def close(self):
        if self.task:
            await asyncio.shield(self.task)
        if self.housekeeping:
            await asyncio.gather(
                asyncio.shield(self.housekeeping), return_exceptions=True
            )

    def register(self, routes, inflight, upload, runner):
        st = self.st

        @routes.post("/v1/storage")
        async def storage(req):
            p = await req.json()
            command = p.get("action")
            require(
                command in ("estimate", "trim"),
                "Choose an available storage operation.",
            )
            if self.busy or upload.locked() or len(inflight) > 1:
                raise Conflict("Finish other saves and backups first.")
            require(
                st.paused() and not st.hold() and not runner.fault,
                "Pause the queue and resolve any interrupted jobs first.",
            )
            expected = None
            if command == "trim":
                expected = p.get("basis")
                require(
                    p.get("confirmed") is True
                    and isinstance(expected, str)
                    and len(expected) == 64,
                    "Confirm the specific shot cache list first.",
                )
            self.housekeeping = asyncio.create_task(
                asyncio.to_thread(reuse.trim, st.root, expected),
                name="Review cached shots",
            )
            result = await asyncio.shield(self.housekeeping)
            return web.json_response(result)

        @routes.get("/v1/backups")
        async def backups(req):
            return web.json_response(self.summary())

        @routes.post("/v1/backups")
        async def start(req):
            p = await req.json()
            require(
                p.get("confirmed") is True,
                "Confirm private backup storage including source recordings.",
            )
            if self.busy or upload.locked() or len(inflight) > 1:
                raise Conflict("Wait for current saves and imports to finish.")
            require(
                st.paused()
                and not runner.fault
                and not st.hold()
                and not st.sql(
                    "SELECT 1 FROM jobs WHERE state IN ('running','stopping')"
                ).fetchone(),
                "Pause the queue and let current work finish before backup.",
            )
            project = p.get("project")
            if project is not None:
                st.data("projects", project)
            key = code()
            self.state = dict(message="Measuring private workspace")
            self.task = asyncio.create_task(
                self.run(key, project), name="Studio private backup"
            )
            return web.json_response(dict(id=key), status=202)

        @routes.get("/v1/backups/{id}")
        async def download(req):
            key = ident(req.match_info["id"])
            doc = read(safe(self.target, key + ".json", file=True))
            path = safe(self.target, key + ".zip", file=True)
            await asyncio.to_thread(require_file, path, doc["sha256"])
            response = web.FileResponse(path)
            response.headers["Content-Disposition"] = (
                f'attachment; filename="studio-{key}.zip"'
            )
            return response

        @routes.post("/v1/projects/{key}/import")
        async def batch(req):
            p = await req.json()
            key = ident(req.match_info["key"])
            st.data("projects", key)
            ids = p.get("ids")
            require(
                type(ids) is list
                and 1 <= len(ids) <= 40
                and all(isinstance(i, str) for i in ids)
                and len(ids) == len(set(ids)),
                "Choose one to 40 distinct programs from the configured inbox.",
            )
            titles = p.get("titles")
            require(
                titles is None or len(ids) == 1, "Choose one disc to map DVD titles."
            )
            if upload.locked():
                raise Conflict("Finish the other transfer first.")
            added = []
            issues = []
            async with upload:
                entries = {
                    x["id"]: x for x in await asyncio.to_thread(inventory, self.inbox)
                }
                seen = {
                    row[0]
                    for row in st.sql(
                        """SELECT json_extract(a.data, '$.sha')
                           FROM assets a JOIN episodes e ON e.id=a.episode
                           WHERE e.project=? AND json_extract(a.data, '$.role')='source'""",
                        key,
                    )
                }
                for uid in ids:
                    try:
                        item = await asyncio.to_thread(
                            pick, self.inbox, uid, code(), entries
                        )
                        require(
                            item["sha"] not in seen,
                            "Already in this project. Use Add episode for another title on the same disc.",
                        )
                        if titles is not None:
                            added.extend(st.disc_titles(key, item, titles))
                            continue
                        added.extend(
                            routing.stage_uploads(
                                st, [item], key, p.get("analyze") is True
                            )
                        )
                        seen.add(item["sha"])
                        runner.notify()
                    except (OSError, Problem) as exc:
                        issues.append(
                            dict(
                                name=entries.get(uid, {}).get(
                                    "name", "Source unavailable"
                                ),
                                detail=str(exc)
                                if isinstance(exc, Problem)
                                else "Check inbox access and available disk space.",
                            )
                        )
            return web.json_response(dict(added=added, issues=issues), status=201)
