"""Local project HTTP surface. Only registered immutable media is served."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import shutil
from urllib.parse import urlsplit

from aiohttp import web
from .core import (
    APP,
    Conflict,
    MAX_TEXT,
    Problem,
    master_digest,
    now,
    one,
    require,
    require_file,
    safe,
    FREE_RESERVE,
    fingerprint,
)
from .intake import inventory, pick, stream
from .transfers import transfer
from .runner import Runner
from .store import Store
from . import routing, master, continuity, handoff, operations, conversions
from studio import serve_media
import studio_access

HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; media-src 'self' blob:; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
}
STATIC = APP / "desk" / "web"
STORE = web.AppKey("production", Store)
RUNNER = web.AppKey("runner", Runner)


def static(folder, name):
    if (
        not re.fullmatch(r"[a-z0-9-]+\.(?:html|css|js|svg)", name)
        or not (folder / name).is_file()
    ):
        raise web.HTTPNotFound()
    response = web.FileResponse(folder / name)
    if name.endswith(".js"):
        response.content_type = "application/javascript"
    return response


def board(root, inbox, hosts, stop=None, config=None):
    from .providers import capacity, describe
    from .features import inspect as inspect_tools

    access = studio_access.middleware()
    features = inspect_tools()

    store = Store(root, config)
    runner = Runner(store, {"inbox": str(inbox), "providers": config or {}})
    allowed = {x.lower() for x in hosts}
    routes = web.RouteTableDef()
    guard = store.guard
    closing = False
    inflight = set()
    upload = asyncio.Lock()
    from .maintenance import Maintenance

    maintenance = Maintenance(store, inbox)
    maintenance.register(routes, inflight, upload, runner)

    @web.middleware
    async def contract(req, handler):
        if closing:
            raise web.HTTPServiceUnavailable()
        write = req.method not in ("GET", "HEAD")
        task = asyncio.current_task()
        try:
            if req.path not in ("/healthz", "/readyz"):
                if urlsplit("//" + req.host).hostname not in allowed or (
                    req.headers.get("Sec-Fetch-Site") == "cross-site"
                    and not (
                        req.method == "GET"
                        and req.path == "/"
                        and req.headers.get("Sec-Fetch-Dest") == "document"
                    )
                ):
                    raise web.HTTPForbidden()
                if write:
                    if req.headers.get("Origin") not in {
                        f"http://{req.host}",
                        f"https://{req.host}",
                    }:
                        raise web.HTTPForbidden()
                    if (
                        req.path.startswith("/v1/")
                        and req.headers.get("X-Desk-Key") != guard
                    ):
                        raise Conflict("Reconnect to the current desk before saving.")
                    if req.path.endswith("/upload") or "save" in req.match_info:
                        require(
                            req.content_type == "application/octet-stream",
                            "Choose a media file to upload.",
                        )
                    else:
                        require(
                            req.content_type == "application/json",
                            "Submit a valid change.",
                        )
                    if maintenance.busy:
                        raise Conflict(
                            "Workspace maintenance is in progress. Wait before saving."
                        )
                    inflight.add(task)
                if maintenance.busy and req.path.startswith("/review/"):
                    raise Conflict(
                        "Workspace maintenance in progress. Reopen the review when it finishes."
                    )
            res = await handler(req)
        except Conflict as exc:
            res = web.json_response({"error": str(exc)}, status=409)
        except Problem as exc:
            res = web.json_response({"error": str(exc)}, status=422)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            res = web.json_response(
                {"error": "Check the selected item and required fields."}, status=400
            )
        except (OSError, sqlite3.Error):
            res = web.json_response(
                {
                    "error": "Storage unavailable. Keep your draft and check the working folder."
                },
                status=503,
            )
        finally:
            inflight.discard(task)
        res.headers.update(HEADERS)
        return res

    app = web.Application(middlewares=[access, contract], client_max_size=12 * MAX_TEXT)
    app[STORE] = store
    app[RUNNER] = runner

    async def life(a):
        runner.start()
        yield
        try:
            await maintenance.close()
            await runner.close()
        finally:
            store.close()

    app.cleanup_ctx.append(life)

    async def drain(a):
        nonlocal closing
        closing = True
        await maintenance.close()
        if inflight:
            await asyncio.wait(tuple(inflight), timeout=6)
        runner.stopping = True
        runner.notify()

    app.on_shutdown.append(drain)

    @routes.get("/healthz")
    async def health(req):
        return web.json_response({"ok": True})

    @routes.get("/readyz")
    async def ready(req):
        if runner.fault or runner.stopping or runner.task.done():
            raise web.HTTPServiceUnavailable()
        store.sql("BEGIN IMMEDIATE")
        try:
            store.sql("UPDATE settings SET value=value WHERE 0")
        finally:
            store.db.rollback()
        return web.json_response(
            dict(
                ok=True,
                build=os.environ.get("STUDIO_BUILD", "desktop"),
                role="projects",
                protocol=1,
                workspace=fingerprint(str(root)),
            )
        )

    @routes.get("/")
    @routes.get("/ui/{name}")
    async def assets(req):
        name = req.match_info.get("name", "index.html")
        return static(
            APP / "web" if name in ("icon.svg", "recorder.js", "view.js", "view.css") else STATIC,
            name,
        )

    @routes.get("/v1/desk")
    async def home(req):
        return web.json_response(
            dict(
                **store.overview(),
                team=studio_access.CURRENT.get(),
                serverTime=now(),
                desktop=bool(stop),
                backup=(
                    maintenance.summary() if not studio_access.CURRENT.get()
                    or studio_access.CURRENT.get()["role"] == "admin"
                    else {"current": None, "recent": [], "busy": maintenance.busy}
                ),
                workspace=fingerprint(str(root)),
                available=max(0, shutil.disk_usage(root).free - FREE_RESERVE),
                build=os.environ.get("STUDIO_BUILD", "desktop"),
                fault=runner.fault,
                providers=describe(store.providers),
                features=features,
                goals=master.GOALS,
                audioTags=master.TAGS,
            )
        )

    measuring = asyncio.Lock()

    @routes.get("/v1/audit")
    async def audit(req):
        after = int(req.query.get("after","0"))
        require(0 <= after <= 2**63 - 1, "Choose a valid audit cursor.")
        return web.json_response(operations.audit(store,after))

    @routes.get("/v1/review-tasks")
    async def review_tasks(req):
        from .notes import review_tasks

        return web.json_response(review_tasks(store, int(req.query.get("offset", "0"))))

    @routes.get("/v1/metrics")
    async def metrics(req):
        sample = operations.measure(store, runner, maintenance)
        return web.Response(
            text=operations.prometheus(sample),
            headers={"Content-Type": "text/plain; version=0.0.4; charset=utf-8"},
        )

    @routes.post("/v1/capacity")
    async def resources(req):
        if measuring.locked():
            raise Conflict("A worker check is in progress. Try again shortly.")
        async with measuring:
            sample = await asyncio.to_thread(capacity, store.providers)
            return web.json_response(
                {**sample, "measured": now(), "health": operations.measure(store, runner, maintenance)}
            )

    @routes.get("/v1/inbox")
    async def files(req):
        return web.json_response(await asyncio.to_thread(inventory, inbox))

    @routes.post("/v1/practice")
    async def practice_project(req):
        from . import practice

        require(
            (await req.json()).get("confirmed") is True,
            "Confirm the local practice project.",
        )
        if upload.locked():
            raise Conflict(
                "Another source is transferring. Try again when it finishes."
            )
        async with upload:
            ep = practice.existing(store)
            if not ep:
                clip = await asyncio.to_thread(practice.build, root)
                require(not closing, "Reopen the desk before creating a sample.")
                ep = practice.create(store, clip)
            return web.json_response({"id": ep["id"]})

    @routes.post("/v1/projects")
    async def addproject(req):
        data = await req.json()
        create = store.setup_project if "requestId" in data else store.project
        return web.json_response(create(data), status=201)

    @routes.get("/v1/projects/{key}/workload")
    async def workload(req):
        from .notes import report
        return web.json_response(report(store, req.match_info["key"]))

    @routes.post("/v1/projects/{key}/episodes")
    async def addcut(req):
        return web.json_response(
            store.episode(req.match_info["key"], await req.json()), status=201
        )

    @routes.get("/v1/episodes/{key}/record")
    async def decisions(req):
        ep = store.get(req.match_info["key"])
        records = [
            dict(
                revision=row["rev"],
                time=row["at"],
                event=row["event"],
                proof=json.loads(row["receipt"]),
            )
            for row in store.sql(
                "SELECT rev,at,event,receipt FROM decisions WHERE episode=? ORDER BY seq",
                ep["id"],
            )
        ]
        return web.json_response(
            dict(episode=ep["id"], version=ep["rev"], history=records),
            headers={
                "Content-Disposition": f'attachment; filename="private-decisions-{ep["id"][:10]}.json"'
            },
        )

    @routes.get("/v1/episodes/{key}/inspection/{job}")
    async def inspection_report(req):
        from .inspection import plan, evidence

        ep = store.get(req.match_info["key"])
        results = store.results(ep)
        review = plan(ep, results)
        require(
            review and review["job"] == req.match_info["job"],
            "Reopen the current shot review.",
        )
        picture = results[review["kind"]]
        return web.json_response(
            dict(
                format="studio-shot-review-v1",
                episode=ep["id"],
                revision=ep["rev"],
                comparison=review,
                sourceSha256=results["conform"]["files"]["reference.mkv"]["sha"],
                pictureSha256=picture["files"]["picture.mkv"]["sha"],
                warnings=picture["warnings"],
                checks=evidence(ep, review["kind"]),
                approval=ep["signatures"].get(review["stage"]),
            ),
            headers={
                "Content-Disposition": f'attachment; filename="shot-review-{review["job"][:12]}.json"'
            },
        )

    @routes.get("/v1/episodes/{key}")
    async def view(req):
        return web.json_response(store.view(req.match_info["key"]))

    @routes.post("/v1/episodes/{key}/upload")
    async def addmedia(req):
        role = req.query.get("role", "source")
        key = req.match_info["key"]
        rev = int(req.headers.get("X-Episode-Revision", "0"))
        if upload.locked():
            raise Conflict(
                "Another source is transferring. Try again when it finishes."
            )
        async with upload:
            if "transfer" in req.query:
                require(role == "source", "Resume only original source files.")
                result = await transfer(req, store, key, rev)
                return web.json_response(result, status=201 if result.get("complete") else 200)
            store.get(key, rev)
            item = await stream(req, store, key, rev, role)
        return web.json_response({"rev": item["rev"]}, status=201)

    @routes.get("/v1/episodes/{key}/captions/{track}/{rev:[0-9]+}")
    async def read_captions(req):
        from .captions import export
        ep = store.get(req.match_info["key"], int(req.match_info["rev"]))
        data = export(ep, req.match_info["track"], req.query.get("draft") == "yes")
        return web.json_response(data, headers={"Cache-Control":"no-store"})

    @routes.post("/v1/episodes/{key}/action")
    async def change(req):
        key = req.match_info["key"]
        p = await req.json()
        action = p.get("action")
        rev = p.get("rev")
        require(type(rev) is int, "Load the latest episode first.")
        ep = store.get(key, rev)
        studio_access.action(store, key, action, p)
        if action == "previewMap":
            from .reconform import preview
            return web.json_response(preview(store, ep, p))
        if action == "comparePoint":
            from .editorial import compare
            return web.json_response(compare(store, ep, p.get("seq")))
        if action == "findTranslation":
            from .notes import memory
            return web.json_response({"matches": memory(
                store, ep, p.get("source"), p.get("similar") is True,
                speaker=p.get("speaker", ""), kind=p.get("kind", "")
            )})
        if action == "previewNotes":
            rows, receipt = continuity.preview(
                store, ep, store.results(ep), p.get("item")
            )
            first = {}
            for row in rows:
                first.setdefault(row["kind"], row)
            examples = [
                first[k]
                for k in ("dialogue", "narration", "sign", "song")
                if k in first
            ]
            return web.json_response({**receipt, "samples": examples})
        if action == "inbox":
            if upload.locked():
                raise Conflict("Another source is transferring.")
            async with upload:
                a = await asyncio.to_thread(pick, inbox, p.get("asset"), key)
                updated = store.asset(key, rev, a)
        elif action == "queue":
            require(not runner.fault, "Restart after checking the worker.")
            jid = store.enqueue(key, rev, p.get("kind"))
            runner.notify()
            return web.json_response({"job": jid}, status=202)
        else:
            if action == "approve":
                require("master" in ep["versions"], "Stage the final candidate first.")
                j = store.job(ep["versions"]["master"])
                await verify(j, "master.mkv")
                await verify(j, "verification.json")
                for name in ("english.srt", "english.ass"):
                    if name in json.loads(j["result"])["files"]:
                        await verify(j, name)
            updated = store.change(key, rev, action, p)
        if updated.get("routing") and action not in ("takeRequest", "draft"):
            routing.advance(store)
            runner.notify()
            updated = store.get(key)
        return web.json_response({"rev": updated["rev"]})

    @routes.post("/v1/queue")
    async def queue(req):
        p = await req.json()
        action = one(
            p.get("action"), ("pause", "resume", "cancel", "retry", "acknowledge")
        )
        if action in ("retry", "resume", "acknowledge"):
            require(
                not runner.fault,
                "Check worker shutdown and restart the desk before resuming.",
            )
        if action == "acknowledge":
            store.acknowledge(p.get("id"), p.get("checked"))
        elif action == "cancel":
            store.cancel(p.get("id"))
        elif action == "retry":
            store.retry(p.get("id"))
        else:
            store.pause(action == "pause")
        runner.notify()
        return web.json_response({"ok": True})

    async def verify(job, name):
        require(job["state"] == "done", "Choose a verified result.")
        files = json.loads(job["result"])["files"]
        require(name in files, "Unregistered output.")
        f = safe(root, "editions", job["id"], name, file=True)
        await asyncio.to_thread(require_file, f, files[name]["sha"])
        return f

    packaging = asyncio.Lock()

    @routes.get("/v1/episodes/{key}/delivery/{job}/{rev}/{sha}", allow_head=False)
    async def package(req):
        if packaging.locked():
            raise Conflict("A delivery is downloading. Wait for it to finish.")
        async with packaging:
            key, rev = req.match_info["key"], int(req.match_info["rev"])
            job = store.job(req.match_info["job"])
            require(
                job["episode"] == key and job["kind"] == "master",
                "Choose this episode's master.",
            )
            ep = store.get(key, rev)
            document = handoff.authorize(
                ep, store.results(ep), job["id"], req.match_info["sha"]
            )
            await verify(job, "verification.json")
            paths = {name: await verify(job, name) for name in document["files"]}

            def current():
                store.get(key, rev)

            current()
            response = web.StreamResponse(
                headers={
                    **HEADERS,
                    "Content-Type": "application/zip",
                    "Content-Disposition": f'attachment; filename="delivery-{job["id"][:12]}.zip"',
                }
            )
            await response.prepare(req)
            try:
                await handoff.stream(document, paths, response.write, current)
                await response.write_eof()
            except (Problem, OSError, sqlite3.Error):
                # Never append an error page to ZIP bytes or finish an invalid download.
                response.force_close()
                if req.transport:
                    req.transport.close()
            return response

    @routes.get("/v1/derivatives/{job}/{name}", allow_head=False)
    async def derivative(req):
        job = store.job(req.match_info["job"])
        name = one(req.match_info["name"], ("derivative.zip", "conversion.json"))
        require(job["kind"] in conversions.KINDS and job["state"] == "done",
                "Choose a finished conversion.")
        result = json.loads(job["result"])

        def current():
            ep = store.get(job["episode"], job["rev"])
            require(fingerprint(ep) == job["fingerprint"], "Release changed. Convert it again.")
            return ep

        ep = current()
        document = conversions.approved(ep, store.results(ep))
        require(result["manifest"] == fingerprint(document)
                and result["master"] == ep["versions"]["master"]
                and result["approved"] is False, "Rebuild this review copy.")
        source = store.job(result["master"])
        for filename in ("verification.json", *document["files"]):
            await verify(source, filename)
        path = await verify(job, name)
        current()
        meta = result["files"][name]
        response = web.StreamResponse(headers={
            **HEADERS,
            "Content-Disposition": f'attachment; filename="{job["kind"]}-{job["id"][:12]}-{name}"',
            "Content-Type": "application/zip" if name.endswith(".zip") else "application/json",
            "Content-Length": str(meta["size"]),
        })
        await response.prepare(req)
        try:
            await conversions.stream(path, meta, response.write, current)
            await response.write_eof()
        except (Problem, OSError, sqlite3.Error):
            response.force_close()
            if req.transport:
                req.transport.close()
        return response

    frame_limit = asyncio.Semaphore(2)
    intact = {}

    @routes.get("/v1/frames/{job}/{index}.png")
    async def frame(req):
        from .detail import still

        async with frame_limit:
            j = store.job(req.match_info["job"])
            key = j["id"]
            require(
                j["state"] == "done" and j["kind"] in ("conform", "render", "sample"),
                "Choose a verified image.",
            )
            meta = json.loads(j["result"])
            label = req.match_info["index"]
            require(
                label.isascii() and label.isdecimal() and len(label) <= 10,
                "Use an integer frame index.",
            )
            index = int(label)
            require(
                0 <= index < meta["clock"]["frames"],
                "Choose a frame inside the selected range.",
            )
            part = "reference.mkv" if j["kind"] == "conform" else "picture.mkv"
            path = safe(root, "editions", key, part, file=True)

            def signature():
                s = path.stat()
                return s.st_ino, s.st_mtime_ns, s.st_size, s.st_ctime_ns

            version = signature()
            if intact.get(key) != version:
                await verify(j, part)
            data = await asyncio.to_thread(still, path, meta["clock"], index)
            require(
                signature() == version, "The picture changed. Check the verified file."
            )
            intact[key] = version
            return web.Response(body=data, content_type="image/png")

    @routes.get("/v1/original/{asset}")
    async def original(req):
        data = store.data("assets", req.match_info["asset"])
        require(
            data["role"] in ("take", "english", "effects"),
            "Choose a recorded take, effects or SRT file.",
        )
        path = safe(root, "assets", data["file"], file=True)
        await asyncio.to_thread(require_file, path, data["sha"])
        response = web.FileResponse(path)
        if (req.query.get("audition") == "1" and data["role"] == "effects"
                and path.suffix.lower() in (".wav", ".flac")):
            response.content_type = "audio/wav" if path.suffix.lower() == ".wav" else "audio/flac"
            return response
        response.headers["Content-Disposition"] = (
            f'attachment; filename="original-{data["id"]}{path.suffix}"'
        )
        response.content_type = "application/octet-stream"
        return response

    @routes.get("/v1/files/{job}/{name}")
    async def artifact(req):
        job = store.job(req.match_info["job"])
        name = req.match_info["name"]
        require(
            name
            in {
                "master.mkv",
                "english.srt",
                "embedded.srt",
                "checks.json",
                "english.ass",
                "dialogue.wav",
                "effects.wav",
                "english-mix.wav",
                "mix.json",
                "sample.mp4",
                "clock.json",
                "envelope.bin",
                "fields.mp4",
                "picture.json",
                "source.pts",
                "reference.pts",
                "verification.json",
                "review.mp4",
                "performance.mp4",
            }
            or re.fullmatch(r"(?:voice|take|character)-\d+\.wav", name),
            "Choose a published output.",
        )
        path = await verify(job, name)
        response = (
            serve_media(path) if name.endswith(".mp4") else web.FileResponse(path)
        )
        if name == "master.mkv":
            ep = store.get(job["episode"])
            sig = ep["signatures"].get("release", {})
            approved = ep["versions"].get("master") == job["id"] and sig.get(
                "digest"
            ) == master_digest(ep)
            kind = "approved" if approved else "review-copy"
            response.headers["Content-Disposition"] = (
                f'attachment; filename="{kind}-{job["id"][:12]}.mkv"'
            )
        return response

    if stop:

        @routes.post("/v1/quit")
        async def quit_local(req):
            if req.remote != "127.0.0.1":
                raise web.HTTPForbidden()
            asyncio.get_running_loop().call_later(0.35, stop.set)
            return web.json_response({"ok": True})

    from .snapshots import register

    register(routes, store, static)
    app.add_routes(routes)
    return app
