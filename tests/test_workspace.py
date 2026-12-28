"""Workspace policy, operations and resumable audio with real loopback services."""

import hashlib
import json
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from test_studio import fixture

import review_audio
import studio_access
from desk import backup
from desk.core import code, now
from desk.http import STORE, board
from studio import Ledger, Project, application, snapshot


class Workspace(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.key = secrets.token_urlsafe(40)
        self.policy = self.root / "team.json"
        self.policy.write_text(
            json.dumps(
                {
                    "gatewayKey": self.key,
                    "members": {
                        "ops": "admin",
                        "writer": "editor",
                        "reader": "viewer",
                        "peer": "approver",
                        "critic": "reviewer",
                    },
                }
            )
        )
        self.library = self.root / "source"
        fixture(self.library)
        self.proj = Project(self.library, {}, verify=True)
        self.state = self.root / "review"

    async def asyncSetUp(self):
        with patch.dict(os.environ, STUDIO_TEAM_FILE=str(self.policy)):
            self.app = board(self.root, self.root / "inbox", ["127.0.0.1"])
            self.review = await self.start(
                application(self.proj, self.state, ["127.0.0.1"])
            )
        self.client = await self.start(self.app)
        self.store = self.app[STORE]

    async def start(self, app):
        client = TestClient(TestServer(app))
        self.addAsyncCleanup(client.close)
        await client.start_server()
        return client

    def headers(self, user, client=None):
        client = client or self.client
        return {
            "Origin": str(client.make_url("/")).rstrip("/"),
            "X-Studio-Gateway": self.key,
            "X-Studio-User": user,
            "X-Desk-Key": self.app[STORE].guard,
            "X-Review-Revision": self.proj.revision,
        }

    async def test_batch_partial_failure_duplicate_and_retry(self):
        from desk.core import Problem
        from desk.intake import inventory

        inbox = self.root / "inbox"
        for file, data in (
            ("a.mkv", b"first"),
            ("b.mkv", b"second"),
            ("c.mkv", b"first"),
        ):
            (inbox / file).write_bytes(data)
        ids = [item["id"] for item in inventory(inbox)]
        project = self.store.project(
            dict(name="Show", mode="manual", language="English")
        )
        url = f"/v1/projects/{project['id']}/import"
        attach = self.store._attach

        def reject_second(key, rev, asset):
            ep = attach(key, rev, asset)
            if asset["file"] == "b.mkv":
                raise Problem("Interrupted attachment")
            return ep

        async def submit():
            result = await self.client.post(
                url, headers=self.headers("writer"), json={"ids": ids}
            )
            self.assertEqual(result.status, 201)
            return await result.json()

        with patch.object(self.store, "_attach", side_effect=reject_second):
            result = await submit()
        self.assertEqual([x["name"] for x in result["added"]], ["a"])
        self.assertEqual([x["name"] for x in result["issues"]], ["b.mkv", "c.mkv"])
        self.assertEqual(len(self.store.overview()["episodes"]), 1)
        result = await submit()
        self.assertEqual([x["name"] for x in result["added"]], ["b"])
        self.assertEqual(len(result["issues"]), 2)
        self.assertEqual(len(self.store.overview()["episodes"]), 2)
        self.assertEqual(self.store.sql("SELECT count(*) FROM assets").fetchone()[0], 2)

    async def test_invalid_config_fails_closed(self):
        with patch.dict(os.environ, STUDIO_TEAM_FILE=str(self.root / "missing")):
            self.assertRaises(ValueError, studio_access.middleware)
        with patch.dict(os.environ, STUDIO_TEAM_FILE=""):
            self.assertRaises(ValueError, studio_access.middleware)

    async def test_role_and_queue_metrics(self):
        c = self.client
        self.assertEqual((await c.get("/healthz")).status, 200)
        self.assertEqual((await c.get("/v1/desk")).status, 403)
        self.assertEqual(
            (await c.get("/v1/desk", headers=self.headers("unknown"))).status, 403
        )
        r = await c.get("/v1/desk", headers=self.headers("reader"))
        self.assertEqual((await r.json())["team"], {"id": "reader", "role": "viewer"})
        for role in ["reader", "critic", "peer"]:
            self.assertEqual(
                (
                    await c.post("/v1/projects", headers=self.headers(role), json={})
                ).status,
                403,
            )
        self.assertEqual(
            (await c.get("/v1/backups", headers=self.headers("writer"))).status, 403
        )
        self.assertEqual(
            (await c.get("/v1/backups", headers=self.headers("ops"))).status, 200
        )
        self.store.pause(True)
        metrics = await (await c.get("/v1/metrics", headers=self.headers("ops"))).text()
        for stat in [
            "worker_up 1",
            "queue_held 1",
            "active_jobs 0",
            "latest_local_backup_age_seconds -1",
        ]:
            self.assertIn("studio_" + stat + "\n", metrics)
        self.assertNotIn(self.key, metrics)
        self.assertNotIn("reader", metrics)

    async def test_separate_release_approval_and_attribution(self):
        c = self.client
        h = self.headers("writer")
        p = await (
            await c.post(
                "/v1/projects",
                headers=h,
                json={"name": "Sample", "language": "English", "mode": "manual"},
            )
        ).json()
        e = await (
            await c.post(
                "/v1/projects/" + p["id"] + "/episodes",
                headers=h,
                json={"name": "First"},
            )
        ).json()
        path = "/v1/episodes/" + e["id"]
        record = await (await c.get(path + "/record", headers=h)).json()
        self.assertEqual(record["history"][0]["proof"]["_actor"]["id"], "writer")
        for who, action, expected in [
            ("writer", "approve", 403),
            ("ops", "approve", 403),
            ("peer", "delivery", 403),
            ("peer", "approve", 422),
        ]:
            r = await c.post(
                path + "/action",
                headers=self.headers(who),
                json={"action": action, "rev": e["rev"]},
            )
            self.assertEqual(r.status, expected)
        for subject in ["writer", "peer"]:
            token = studio_access.CURRENT.set({"id": subject, "role": "approver"})
            try:
                body = {"name": "typed"}
                if subject == "writer":
                    self.assertRaises(
                        web.HTTPForbidden,
                        studio_access.action,
                        self.store,
                        e["id"],
                        "approve",
                        body,
                    )
                else:
                    studio_access.action(self.store, e["id"], "approve", body)
                    self.assertEqual(body["name"], "peer")
            finally:
                studio_access.CURRENT.reset(token)

    async def test_gateway_revocation_and_restart_free_rotation(self):
        for client, route in [(self.client, "/v1/desk"), (self.review, "/api/catalog")]:
            self.assertEqual(
                (
                    await client.get(route, headers=self.headers("reader", client))
                ).status,
                200,
            )
        config = json.loads(self.policy.read_bytes())
        del config["members"]["reader"]
        self.policy.write_text(json.dumps(config))
        for client, route in [(self.client, "/v1/desk"), (self.review, "/api/catalog")]:
            self.assertEqual(
                (
                    await client.get(route, headers=self.headers("reader", client))
                ).status,
                403,
            )
        self.policy.write_text("{")
        for client in (self.client, self.review):
            self.assertEqual((await client.get("/readyz")).status, 503)
            self.assertEqual((await client.get("/healthz")).status, 200)
        config["gatewayKey"] = secrets.token_urlsafe(48)
        self.policy.write_text(json.dumps(config))
        self.assertEqual(
            (await self.client.get("/v1/desk", headers=self.headers("writer"))).status,
            403,
        )
        self.key = config["gatewayKey"]
        self.assertEqual(
            (await self.client.get("/v1/desk", headers=self.headers("writer"))).status,
            200,
        )

    async def test_admin_audit_pagination_and_release_withdrawal(self):
        c = self.client
        st = self.store
        person = studio_access.CURRENT.set({"role": "editor", "id": "writer"})
        try:
            p = st.project(
                {"name": "Private name", "language": "English", "mode": "manual"}
            )
            e = st.episode(p["id"], {"name": "Private cut"})
            with st.db:
                e["signatures"]["release"] = {"file": "a" * 64}
                st.update(
                    e, "release", {"file": "a" * 64, "playback": "Private studio"}
                )
                e["signatures"].clear()
                st.update(e, "cues", {"en": "Private subtitle"})
                for _ in range(199):
                    st.record(e, "queued", {})
        finally:
            studio_access.CURRENT.reset(person)
        self.assertEqual(
            (await c.get("/v1/audit", headers=self.headers("writer"))).status, 403
        )
        a = self.headers("ops")
        first = await (await c.get("/v1/audit", headers=a)).json()
        self.assertNotIn("Private", json.dumps(first))
        self.assertTrue(first["more"])
        self.assertEqual(first["events"][2]["transition"]["revoked"], "a" * 64)
        self.assertEqual(first["events"][1]["actor"]["id"], "writer")
        more = await (
            await c.get("/v1/audit?after=" + str(first["next"]), headers=a)
        ).json()
        self.assertEqual(len(more["events"]), 2)
        self.assertFalse(more["more"])
        self.assertIn(
            "studio_revoked_releases_24h 1",
            await (await c.get("/v1/metrics", headers=a)).text(),
        )

    async def test_notes_follow_verified_subject(self):
        c = self.review
        self.assertEqual((await c.get("/api/catalog")).status, 403)
        note = {
            "key": "E001",
            "kind": "picture",
            "frame": 102,
            "text": "Check",
            "author": "typed",
        }
        r = await c.post("/api/notes", headers=self.headers("critic", c), json=[note])
        self.assertEqual(r.status, 201)
        rows = await (
            await c.get("/api/notes", headers=self.headers("reader", c))
        ).json()
        self.assertEqual(rows[0]["author"], "critic")
        self.assertEqual(
            (
                await c.post(
                    "/api/notes", headers=self.headers("reader", c), json=[note]
                )
            ).status,
            403,
        )

    def bundle(self, wrong=False):
        item = self.proj.items["E001"]
        data = b"x" * (review_audio.BLOCK + 32)
        track = {
            "id": "one",
            "name": "Entry",
            "actor": "",
            "kind": "take",
            "created": 1,
            "gain": 1,
            "enabled": True,
            "offset": 0,
            "cue": "C001",
            "at": 30,
            "out": 1190,
            "cueBinding": "changed" if wrong else item["cueBindings"]["C001"],
            "bytes": len(data),
            "sha256_4MiB": [review_audio.sha(data)],
        }
        head = json.dumps(
            {
                "schema": 2,
                "project": "test",
                "revision": self.proj.revision,
                "key": "E001",
                "binding": item["binding"],
                "durationMs": 2030,
                "firstPictureMs": 30,
                "tracks": [track],
            }
        ).encode()
        blob = b"RSV2" + len(head).to_bytes(4, "little") + head + data
        parts = [blob[: review_audio.BLOCK], blob[review_audio.BLOCK :]]
        return parts, {"bytes": len(blob), "hashes": list(map(review_audio.sha, parts))}

    async def test_chunk_resume_restore_and_snapshot(self):
        c = self.review
        h = self.headers("writer", c)
        path = "/api/audio/E001"
        parts, info = self.bundle()
        start = {**info, "op": "start"}
        finish = {**info, "op": "finish"}
        r = await c.post(path, json=start, headers={**h, "X-Review-Revision": "other"})
        self.assertEqual(r.status, 409)
        key = (await (await c.post(path, json=start, headers=h)).json())["id"]
        base = path + "/" + key + "/"
        self.assertEqual(
            (await c.post(base + "0", headers=h, data=b"wrong")).status, 400
        )
        self.assertEqual(
            (await c.post(base + "0", headers=h, data=parts[0])).status, 200
        )
        self.assertEqual((await c.post(path, json=finish, headers=h)).status, 400)
        self.assertEqual(await (await c.get(path, headers=h)).json(), [])
        self.assertEqual(
            (await (await c.post(path, json=start, headers=h)).json())["missing"], [1]
        )
        self.assertEqual(
            (await c.post(base + "1", headers=h, data=parts[1])).status, 200
        )
        for _ in range(2):
            self.assertEqual((await c.post(path, json=finish, headers=h)).status, 200)
        saves = await (await c.get(path, headers=h)).json()
        self.assertEqual(len(saves), 1)
        self.assertEqual(saves[0]["author"], "writer")
        copied = self.root / "reviews" / code() / "reviews.sqlite3"
        snapshot(self.state / "reviews.sqlite3", copied)
        ledger = Ledger(copied.parent, self.proj.revision)
        for i, part in enumerate(parts):
            self.assertEqual(
                review_audio.process(
                    self.proj, ledger, "E001", "read", key=key, part=i
                ),
                part,
            )
        # Keep every fixture inside the owned test directory.
        archive = self.root / "bundle.zip"
        report = backup.create(self.root, self.root / "inbox", archive)
        backup.restore(archive, self.root / "copy", report["sha256"])
        copy = Ledger(
            self.root / "copy" / "reviews" / copied.parent.name, self.proj.revision
        )
        self.assertEqual(review_audio.process(self.proj, copy, "E001", "list"), saves)
        with copy.connection() as con:
            con.execute("UPDATE voice_blocks SET data=?", (b"changed",))
        self.assertRaises(ValueError, backup.check_contents, self.root / "copy")

    async def test_incompatible_cue_never_appears(self):
        ledger = Ledger(self.state, self.proj.revision)
        parts, info = self.bundle(wrong=True)
        args = (self.proj, ledger, "E001")
        key = review_audio.process(*args, "start", info)["id"]
        for i, part in enumerate(parts):
            review_audio.process(*args, "write", part, key, i)
        self.assertRaises(ValueError, review_audio.process, *args, "finish", info)
        self.assertEqual(review_audio.process(*args, "list"), [])

    async def test_embedded_audio_round_trip(self):
        jid = code()
        folder = self.root / "editions" / jid
        fixture(folder)
        (folder / "review.mp4").write_bytes((folder / "example.mp4").read_bytes())
        meta = folder / "catalog.json"
        meta.write_text(meta.read_text().replace("example.mp4", "review.mp4"))
        self.proj = Project(folder, {}, verify=True)
        res = {
            "files": {
                f: {"sha": hashlib.sha256((folder / f).read_bytes()).hexdigest()}
                for f in ("catalog.json", "review.mp4")
            }
        }
        self.store.sql(
            "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) VALUES(?,?,1,'review','done',?,'sample','{}',?)",
            jid,
            code(),
            now(),
            json.dumps(res),
        )
        c = self.client
        h = self.headers("critic")
        h.pop("X-Desk-Key")
        url = "/review/" + jid + "/api/"
        cat = await (await c.get(url + "catalog", headers=h)).json()
        assert cat["savePermission"] and cat["team"]["id"] == "critic"
        path = url + "audio/E001"
        parts, meta = self.bundle()

        async def send(verb):
            resp = await c.post(path, json=dict(meta, op=verb), headers=h)
            self.assertEqual(resp.status, 200, await resp.text())
            return await resp.json()

        start = await send("start")
        stem = path + "/" + start["id"] + "/"
        for i, p in enumerate(parts):
            resp = await c.post(stem + str(i), data=p, headers=h)
            self.assertEqual(resp.status, 200, await resp.text())
        self.assertEqual((await send("finish"))["tracks"], 1)
        reader = self.headers("reader")
        self.assertEqual(
            (await c.post(path, json=dict(meta, op="start"), headers=reader)).status,
            403,
        )
        self.assertEqual(
            (await (await c.get(path, headers=reader)).json())[0]["author"], "critic"
        )
        for i, p in enumerate(parts):
            self.assertEqual(
                await (await c.get(stem + str(i), headers=reader)).read(), p
            )
