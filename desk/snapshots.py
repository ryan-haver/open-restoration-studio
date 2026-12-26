"""Resolve the audited player against immutable production snapshots."""

from __future__ import annotations
import asyncio
import json
from collections import OrderedDict
from aiohttp import web
import review_audio
import studio_access
from .core import APP, Conflict, ident, require, safe, require_file
from studio import Ledger, Project, serve_media, stamp


def register(routes, store, static):
    snapshots = OrderedDict()
    gate = asyncio.Lock()

    def load(job):
        name = job["id"]
        result = json.loads(job["result"])
        folder = safe(store.root, "editions", name)
        for part in ("catalog.json", "review.mp4"):
            f = safe(folder, part, file=True)
            require_file(f, result["files"][part]["sha"])
        proj = Project(folder, {}, verify=True)
        db = Ledger(safe(store.root, "reviews", name), proj.revision)
        db.remember(proj)
        return proj, db

    async def lookup(req):
        name = ident(req.match_info["id"])
        async with gate:
            if name not in snapshots:
                job = store.job(name)
                require(
                    job["state"] == "done"
                    and "catalog.json" in json.loads(job["result"])["files"],
                    "Choose a generated review snapshot.",
                )
                snapshots[name] = await asyncio.to_thread(load, job)
                if len(snapshots) > 8:
                    snapshots.popitem(last=False)
            snapshots.move_to_end(name)
            project, db = snapshots[name]
        if (
            req.method == "POST"
            and req.headers.get("X-Review-Revision") != project.revision
        ):
            raise Conflict("Load this edition before adding notes.")
        await asyncio.to_thread(project.assert_current)
        return project, db

    review_audio.register(routes, "/review/{id}", lookup)

    @routes.get("/review/{id}/")
    @routes.get("/review/{id}/{name}")
    async def page(req):
        ident(req.match_info["id"])
        return static(APP / "web", req.match_info.get("name", "index.html"))

    @routes.get("/review/{id}/api/catalog")
    async def catalog(req):
        p, db = await lookup(req)
        editions = await asyncio.to_thread(db.editions, p.catalog["id"])
        return web.json_response(
            {
                **p.catalog,
                **editions,
                "desktop": False,
                "build": "snapshot",
                "protocol": 2,
                **studio_access.capabilities(),
                "episode": store.job(req.match_info["id"])["episode"],
            }
        )

    @routes.get("/review/{id}/api/item/{cut}")
    async def item(req):
        p, _ = await lookup(req)
        return web.json_response(p.items[req.match_info["cut"]])

    @routes.get("/review/{id}/api/media/{cut}")
    async def movie(req):
        p, _ = await lookup(req)
        f = p.movies[req.match_info["cut"]]
        require(p.files[f] == stamp(f), "Reconnect this verified media.")
        return serve_media(f)

    @routes.get("/review/{id}/api/backup")
    async def backup(req):
        p, db = await lookup(req)
        return web.json_response(
            await asyncio.to_thread(
                db.export, p.catalog["id"], req.query.get("revision", p.revision)
            )
        )

    @routes.get("/review/{id}/api/notes")
    async def notes(req):
        _, db = await lookup(req)
        return web.json_response(
            await asyncio.to_thread(db.list, req.query.get("history") == "1")
        )

    @routes.post("/review/{id}/api/notes")
    async def add(req):
        p, db = await lookup(req)
        rows = await req.json()
        require(type(rows) is list and 0 < len(rows) <= 500, "Check note count.")
        return web.json_response(
            await asyncio.to_thread(db.add, [p.record(studio_access.authored(x)) for x in rows]), status=201
        )

    @routes.post("/review/{id}/api/notes/{name}")
    async def change(req):
        p, db = await lookup(req)
        body = await req.json()
        key = req.match_info["name"]
        if key == "restore":
            result = await asyncio.to_thread(db.restore, p, body)
        else:
            result = await asyncio.to_thread(
                db.update, key, body["rev"], body["state"], req[studio_access.ACTOR] if studio_access.ACTOR in req else body["author"]
            )
        return web.json_response(result)
