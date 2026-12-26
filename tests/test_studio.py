"""Run with python -B -m unittest discover -s tests from the app directory."""

import asyncio
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import Ledger, Project, application, media_mounts, snapshot, validate_item
from tools.portable import package


def fixture(lib):
    lib.mkdir()
    video = bytes(range(256)) * 4
    (lib / "example.mp4").write_bytes(video)
    item = {
        "key": "E001",
        "parent": "E001",
        "start": 100,
        "stop": 150,
        "pts": 30,
        "duration": 2030,
        "fps": [25, 1],
        "columns": 1,
        "variants": {"a": "Reference"},
        "primary": "a",
        "issues": [],
        "rows": [{"id": "C001", "in": 30, "out": 1190, "en": "Check"}],
    }
    # The parent used by this test is a single cut on its own title clock.
    manifest = {
        "catalog": {
            "schema": 1,
            "id": "test",
            "initial": {"key": "E001"},
            "items": [item],
        },
        "movies": {
            "E001": ["library", "example.mp4", hashlib.sha256(video).hexdigest()]
        },
        "plates": {},
    }
    (lib / "catalog.json").write_text(json.dumps(manifest), encoding="utf-8")
    return item


class TestAudioClock(unittest.TestCase):
    def test_fractional_average_requires_every_frame(self):
        from fractions import Fraction

        with patch.object(
            sys, "path", [str(Path(__file__).resolve().parents[1] / "tools"), *sys.path]
        ):
            from import_cut import verified_rate
        pts = [round(i * 1001 / 24000, 3) for i in range(192)]
        for probe in [
            {"avg_frame_rate": "2397/100", "r_frame_rate": "24000/1001"},
            {"avg_frame_rate": "0/0", "r_frame_rate": "24000/1001"},
            {"avg_frame_rate": "2398/100"},
        ]:
            self.assertEqual(verified_rate(probe, pts), Fraction(24000, 1001))
            self.assertRaisesRegex(
                ValueError, "discontinuous", verified_rate, probe, pts[:72] + pts[73:]
            )

    def test_invalid_start_is_distinct_from_end_error(self):
        with patch.object(
            sys, "path", [str(Path(__file__).resolve().parents[1] / "tools"), *sys.path]
        ):
            import import_cut

        for millis in (-1, 3000):
            with self.subTest(millis=millis):
                probe = {
                    "streams": [{"sample_rate": "48000"}],
                    "frames": [
                        {
                            "best_effort_timestamp_time": str(millis / 1000),
                            "nb_samples": (4000 - millis) * 48,
                        }
                    ],
                }
                with (
                    patch.object(import_cut, "run", return_value=json.dumps(probe)),
                    self.assertRaisesRegex(
                        ValueError, rf"Decoded audio starts at {millis}\.000 ms"
                    ),
                ):
                    import_cut.coverage("synthetic", 4000)

    def test_start_must_fit_after_rounding_to_48khz(self):
        with patch.object(
            sys, "path", [str(Path(__file__).resolve().parents[1] / "tools"), *sys.path]
        ):
            import import_cut

        # Both presentations are before 3 s. Only one rounds to sample
        # 143999. The next integer sample is outside the supported range.
        for timestamp, valid in (
            ("2.999989", True),
            ("2.999990", False),
            ("-0.000001", False),
        ):
            probe = {
                "streams": [{"sample_rate": "48000"}],
                "frames": [
                    {"best_effort_timestamp_time": timestamp, "nb_samples": 48000}
                ],
            }
            with (
                self.subTest(timestamp=timestamp),
                patch.object(import_cut, "run", return_value=json.dumps(probe)),
            ):
                if valid:
                    actual = import_cut.coverage("synthetic", 4000)
                    self.assertEqual(actual["startSamples48k"], 143999)
                else:
                    with self.assertRaisesRegex(ValueError, "Decoded audio starts at"):
                        import_cut.coverage("synthetic", 4000)


class TestReview(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="studio-check-")
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name)
        self.library, self.state = self.parent / "source", self.parent / "notes"
        self.item = fixture(self.library)
        self.project = Project(self.library, {}, verify=True)
        self.stop = asyncio.Event()
        self.client = TestClient(
            TestServer(application(self.project, self.state, ["127.0.0.1"], self.stop))
        )
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.headers = {
            "Origin": str(self.client.make_url("/")).rstrip("/"),
            "X-Review-Revision": self.project.revision,
        }
        self.note = {
            "key": "E001",
            "kind": "picture",
            "frame": 102,
            "text": "Check this expression.",
        }

    async def post(self, body, path="/api/notes", headers=None):
        return await self.client.post(
            path, json=body, headers=self.headers if headers is None else headers
        )

    async def read(self, path):
        response = await self.client.get(path)
        self.assertEqual(response.status, 200)
        return await response.json()

    async def test_status_and_files(self):
        for path in ["/healthz", "/readyz"]:
            self.assertTrue((await self.read(path))["ok"])
        self.assertNotIn("movies", await self.read("/api/catalog"))
        self.assertEqual((await self.read("/api/item/E001"))["rows"][0]["id"], "C001")
        r = await self.client.get("/api/media/E001", headers={"Range": "bytes=31-66"})
        self.assertEqual((r.status, await r.read()), (206, bytes(range(31, 67))))
        self.assertEqual(r.content_type, "video/mp4")
        self.assertEqual((await self.client.head("/api/media/E001")).status, 200)
        self.assertEqual((await self.client.get("/api/media/missing")).status, 404)
        self.assertEqual((await self.client.get("/studio.py")).status, 404)

    async def test_inspection_formats(self):
        for ext in ("webp", "png"):
            name = "still." + ext
            data = b"frame bytes"
            (self.library / name).write_bytes(data)
            self.project.plates["E001"] = (
                self.library,
                {
                    "frames": [{"a": name}],
                    "digests": {name: hashlib.sha256(data).hexdigest()},
                },
            )
            r = await self.client.get("/api/frame/E001/0/a")
            self.assertEqual(r.status, 200)
            self.assertEqual(r.content_type, "image/" + ext)
            self.assertEqual(await r.read(), data)

    async def test_atomic_group(self):
        r = await self.post([self.note, dict(self.note, frame=150)])
        self.assertEqual(r.status, 400)
        self.assertEqual(await self.read("/api/notes"), [])
        for delta in [
            {"frame": 99},
            {"key": "absent"},
            {"cue": "wrong"},
            {"issue": "unknown"},
            {"frame": True},
            {"text": ""},
            {"variant": "absent"},
            {"kind": "other"},
        ]:
            self.assertEqual((await self.post([self.note | delta])).status, 400)

    async def test_read_only_inputs(self):
        libbytes = (self.library / "catalog.json").read_bytes()
        row = self.note | {
            "kind": "subtitle",
            "cue": "C001",
            "proposal": {"in": 100, "out": 135, "en": "A change"},
        }
        self.assertEqual((await self.post([row])).status, 201)
        self.assertEqual((await self.read("/api/notes"))[0]["proposal"]["out"], 135)
        self.assertEqual((self.library / "catalog.json").read_bytes(), libbytes)
        self.assertEqual((await self.read("/api/item/E001"))["rows"][0]["en"], "Check")

    async def test_revision_and_origin(self):
        r = await self.post(
            [self.note], headers=self.headers | {"X-Review-Revision": "earlier"}
        )
        self.assertEqual(r.status, 409)
        r = await self.post(
            [self.note], headers=self.headers | {"Origin": "https://invalid.example"}
        )
        self.assertEqual(r.status, 403)
        self.assertEqual(await self.read("/api/notes"), [])

    async def test_racing_updates_restart_and_backup(self):
        doc = (await (await self.post([self.note])).json())[0]
        path = "/api/notes/" + doc["id"]
        change = {"rev": 1, "state": "resolved", "author": "Review"}
        statuses = await asyncio.gather(*(self.post(change, path) for _ in range(2)))
        self.assertEqual(sorted(x.status for x in statuses), [200, 409])
        self.assertEqual(len(await self.read("/api/notes?history=1")), 2)
        rev = self.project.revision
        self.assertEqual(Ledger(self.state, rev).list()[0]["state"], "resolved")
        self.assertEqual(Ledger(self.state, "new-master").list(), [])
        other = Ledger(self.parent / "restore", rev)
        with Ledger(self.state, rev).connection() as src, other.connection() as dst:
            src.backup(dst)
        self.assertEqual(other.list(True), await self.read("/api/notes?history=1"))

    async def test_bad_timing_rejected(self):
        with self.assertRaises(ValueError):
            validate_item(dict(self.item, duration=2000))
        with self.assertRaises(ValueError):
            validate_item(dict(self.item, rows=self.item["rows"] * 2))

    async def test_transfer_rechecks_digest(self):
        out = self.parent / "copy"
        count, _ = package(self.library, self.parent, out)
        self.assertEqual(count, 1)
        verified = Project(out, media_mounts(out, self.parent), True)
        self.assertEqual(verified.revision, self.project.revision)
        with self.assertRaises(ValueError):
            package(self.library, self.parent, out)
        (out / "example.mp4").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            Project(out, {}, True)

    async def test_history_replay_and_checked_copy(self):
        for begin, end in ((0, 400), (400, 601)):
            response = await self.post(
                [dict(self.note, text=f"Note {n}") for n in range(begin, end)]
            )
            self.assertEqual(response.status, 201)
        first = (await self.read("/api/notes"))[0]
        decision = await self.post(
            {"rev": 1, "state": "resolved", "author": "Second reviewer"},
            "/api/notes/" + first["id"],
        )
        self.assertEqual(decision.status, 200)
        data = await self.read("/api/backup")
        self.assertEqual((len(data["notes"]), len(data["history"])), (601, 602))
        self.assertEqual(data["notes"][0]["state"], "resolved")
        backup = self.parent / "copy.db"
        restored = self.parent / "new"
        before = snapshot(self.state / "reviews.sqlite3", backup)
        self.assertEqual(before, snapshot(backup, restored / "reviews.sqlite3"))
        with self.assertRaises(FileExistsError):
            snapshot(backup, restored / "reviews.sqlite3")
        self.assertEqual(
            Ledger(restored, self.project.revision).list(True), data["history"]
        )

        # Resume after only one batch made it to a fresh review ledger.
        second = Ledger(self.parent / "resume", self.project.revision)
        batches = self.batches(data)

        def send(batch):
            return second.restore(self.project, batch)

        self.assertEqual(send(batches[0])["added"], 250)
        for batch in batches:
            self.assertFalse(send(batch)["rejected"])
        self.assertEqual(sum(send(b)["exists"] for b in batches), 602)
        self.assertEqual(second.list(True), data["history"])
        self.assertEqual(second.list(), data["notes"])
        conflict = batches[-1]
        conflict["events"][-1]["row"]["changedBy"] = "Other"
        check = await (await self.post(conflict, "/api/notes/restore")).json()
        self.assertEqual(len(check["rejected"]), 1)
        self.assertIn("Conflicting", check["rejected"][0]["reason"])
        self.assertEqual(
            (await self.read("/api/notes"))[0]["changedBy"], "Second reviewer"
        )

    def batches(self, backup):
        events = [
            {"row": row, "anchor": backup["anchors"][row["id"]]}
            for row in backup["history"]
        ]
        return [
            {
                "project": backup["project"],
                "revision": backup["revision"],
                "transfer": False,
                "events": events[i : i + 250],
            }
            for i in range(0, len(events), 250)
        ]

    def edition(self, **changes):
        manifest = self.library / "catalog.json"
        data = json.loads(manifest.read_bytes())
        data["catalog"]["items"][0].update(changes)
        manifest.write_text(json.dumps(data), encoding="utf8")
        project = Project(self.library, {})
        ledger = Ledger(self.state, project.revision)
        ledger.remember(project)
        return project, ledger

    async def test_edition_opt_in_and_changed_anchor(self):
        note = dict(
            self.note,
            kind="subtitle",
            cue="C001",
            proposal={"in": 100, "out": 129, "en": "Text only", "fields": ["en"]},
        )
        submitted = await self.post(
            [
                note,
                dict(self.note, kind="audio", mixId="m1", mix="Mix"),
                dict(self.note, kind="audio", mixId="m2", mix="Mix"),
            ]
        )
        self.assertEqual(submitted.status, 201)
        before = await self.read("/api/backup")
        payload = self.batches(before)[0]
        p, db = self.edition(title="New spelling")
        self.assertFalse(db.list())
        self.assertEqual(
            db.editions("test")["earlier"],
            [{"revision": self.project.revision, "count": 3}],
        )
        self.assertEqual(db.export("test", self.project.revision), before)
        with self.assertRaises(ValueError):
            db.restore(p, payload)
        payload["transfer"] = True
        self.assertEqual(db.restore(p, payload)["added"], 3)
        self.assertEqual(db.list(), before["notes"])
        self.assertEqual(db.restore(p, payload)["exists"], 3)
        p, db = self.edition(rows=[dict(self.item["rows"][0], en="Changed")])
        checked = db.restore(p, payload)
        self.assertEqual(checked["added"], 2)
        self.assertEqual(checked["rejected"][0]["index"], 0)
        self.assertEqual({n["mixId"] for n in db.list()}, {"m1", "m2"})
        p, db = self.edition(variants={"a": "Other version"})
        self.assertEqual(len(db.restore(p, payload)["rejected"]), 3)
        with self.assertRaises(ValueError):
            db.restore(p, dict(payload, project="different"))
        self.assertEqual(db.list(), [])

    async def test_verify_mount_readiness_and_history_preconditions(self):
        self.assertEqual((await self.client.get("/readyz")).status, 200)
        (self.library / "example.mp4").write_bytes(b"changed")
        self.assertEqual((await self.post([self.note])).status, 503)
        self.assertEqual(await self.read("/api/notes"), [])
        with self.assertRaisesRegex(ValueError, "Media changed"):
            Project(self.library, {})
        for path in ("/readyz", "/api/media/E001"):
            self.assertEqual((await self.client.get(path)).status, 503)
        self.assertEqual((await self.client.get("/healthz")).status, 200)
        raw = json.loads((self.library / "catalog.json").read_bytes())
        raw["catalog"]["items"][0]["exact"] = True
        raw["movies"]["E001"][2] = hashlib.sha256(b"changed").hexdigest()
        raw["plates"]["E001"] = {"slot": "lost"}
        (self.library / "catalog.json").write_text(json.dumps(raw), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "Required inspection"):
            Project(self.library, {})
        with self.assertRaises(ValueError):
            application(Project(self.library, {}, False), self.state, ["127.0.0.1"])

    async def test_malformed_and_reordered_history(self):
        await self.post([self.note])
        data = await self.read("/api/backup")
        payload = self.batches(data)[0]
        event = payload["events"][0]
        failed = [
            None,
            dict(
                event,
                row=dict(
                    event["row"],
                    rev=3,
                    state="resolved",
                    changed=125,
                    changedBy="Other",
                ),
            ),
            dict(
                event,
                row=dict(
                    event["row"], rev=2, text="Replaced", changed=124, changedBy="Other"
                ),
            ),
            dict(event, row=dict(event["row"], time=False)),
        ]
        resp = await self.post(dict(payload, events=failed), "/api/notes/restore")
        self.assertEqual(len((await resp.json())["rejected"]), 4)
        resp = await self.post(
            dict(payload, events=[event] * 501), "/api/notes/restore"
        )
        self.assertEqual(resp.status, 400)
        self.assertEqual(await self.read("/api/backup"), data)

    async def test_stop_only_desktop(self):
        self.assertFalse(self.stop.is_set())
        self.assertTrue((await self.read("/api/catalog"))["desktop"])
        self.assertEqual((await self.post({}, "/api/quit")).status, 200)
        await asyncio.wait_for(self.stop.wait(), 1)
