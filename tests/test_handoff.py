"""A successful delivery is complete, minimal and tied to the signed edition."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import BadZipFile, ZipFile

from desk import handoff, master
from desk.core import Conflict, Problem, fingerprint, master_digest
from tools.verify_delivery import verify


class Delivery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / "delivery.zip"
        self.sources = {
            "master.mkv": b"frame" * 440000,
            "english.srt": b"1\n00:00:01,000 --> 00:00:02,000\nOne",
            "english.ass": b"[Events]\n",
            "verification.json": b'{"private":"Private fixture name"}',
            "studio-take.wav": b"Private recording",
        }
        self.files = {}
        self.paths = {}
        for name, data in self.sources.items():
            self.files[name] = dict(
                size=len(data), sha=hashlib.sha256(data).hexdigest()
            )
            self.paths[name] = self.root / name
            self.paths[name].write_bytes(data)
        self.ep = dict(
            draft=dict(goal="english"),
            versions=dict(master="edition"),
            signatures=dict(picture=dict(name="Fixture reviewer")),
        )
        self.result = dict(
            goal="english",
            passed=True,
            decisions=master.signed_inputs(self.ep),
            files=self.files,
            masterSha256=self.files["master.mkv"]["sha"],
            masterBytes=self.files["master.mkv"]["size"],
            english={
                ext: self.files["english." + ext]["sha"] for ext in ("srt", "ass")
            },
            clock=dict(frames=75, fps=[25, 1], audioSamples=144000, audioRate=48000),
            subtitles=1,
        )
        self.ep["signatures"]["release"] = dict(
            name="Fixture reviewer",
            digest=master_digest(self.ep),
            rightsConfirmed=True,
            tracksChecked=True,
            file=self.result["masterSha256"],
            verification=self.files["verification.json"]["sha"],
        )
        self.doc = handoff.manifest(self.result)
        self.pin = fingerprint(self.doc)
        self.parts = []

    async def send(self, packet):
        self.assertLess(len(packet), 1048576 + 8192)
        self.parts.append(packet)

    async def build(self, doc, check=lambda: None):
        self.parts.clear()
        await handoff.stream(doc, self.paths, self.send, check)
        self.archive.write_bytes(b"".join(self.parts))
        return verify(self.archive, fingerprint(doc))

    async def test_allowlist_and_pinned_verification(self):
        actual = await self.build(self.doc)
        self.assertEqual(self.doc, actual)
        self.assertGreater(len(self.parts), 3)
        with ZipFile(self.archive) as zf:
            self.assertEqual(
                set(zf.namelist()), set(self.doc["files"]) | {"manifest.json"}
            )
            self.assertNotIn(b"Private", zf.read("manifest.json"))
            self.assertNotIn(b"Fixture reviewer", zf.read("manifest.json"))
            for name in ("master.mkv", "english.srt", "english.ass"):
                self.assertEqual(zf.read(name), self.sources[name])
        self.assertRaises(ValueError, verify, self.archive, "0" * 64)
        with ZipFile(self.archive, "a") as zf:
            zf.writestr("studio-take.wav", b"not part of the package")
        self.assertRaises(ValueError, verify, self.archive, self.pin)

    async def test_explicit_srt_only_for_unrepresentable_edges(self):
        self.result["english"].update(assAvailable=False, ass=None)
        del self.files["english.ass"]
        doc = handoff.manifest(self.result)
        self.assertEqual(doc["omittedASS"], "timing")
        self.assertEqual(set(doc["files"]), {"english.srt", "master.mkv"})
        with patch.object(master, "verify_plan"):
            approved = handoff.authorize(
                self.ep, dict(master=self.result, language=dict(assAvailable=False)),
                "edition", fingerprint(doc),
            )
        self.assertEqual(await self.build(approved), doc)
        del doc["omittedASS"]
        with self.assertRaises(ValueError):
            await self.build(doc)

    async def test_picture_only_and_dub(self):
        for goal in ("picture", "dub"):
            doc = handoff.manifest(
                {**self.result, "goal": goal, "subtitles": int(goal == "dub")}
            )
            receipt = await self.build(doc)
            self.assertEqual("english.ass" in receipt["files"], goal == "dub")
            self.assertEqual("english.srt" in receipt["files"], goal == "dub")

    async def test_changed_file_and_revoked_release_leave_no_valid_zip(self):
        def withdrawn():
            if self.parts:
                raise Conflict("revision changed")

        with self.assertRaises(Conflict):
            await self.build(self.doc, withdrawn)
        self.assertTrue(self.parts)
        self.assertRaises(BadZipFile, ZipFile, io.BytesIO(b"".join(self.parts)))
        self.paths["english.srt"].write_bytes(b"x" * len(self.sources["english.srt"]))
        with self.assertRaises(Problem):
            await self.build(self.doc)
        self.assertRaises(BadZipFile, ZipFile, io.BytesIO(b"".join(self.parts)))

    async def test_repacked_data_with_correct_zip_crc_is_refused(self):
        await self.build(self.doc)
        with ZipFile(self.archive) as zf:
            files = {k: zf.read(k) for k in zf.namelist()}
        files["english.ass"] = b"-" * len(files["english.ass"])
        with ZipFile(self.archive, "w") as zf:
            for name, data in files.items():
                zf.writestr(name, data)
        self.assertRaises(ValueError, verify, self.archive, self.pin)

    def test_stale_and_unsigned_packages_cannot_start(self):
        def access(ep, job="edition", pin=None):
            return handoff.authorize(ep, dict(master=self.result), job, pin or self.pin)

        # The full live approval path is exercised by tests/desk_cases.py.
        with patch.object(master, "verify_plan") as verified:
            self.assertEqual(access(self.ep), self.doc)
            verified.assert_called_once()
            self.assertRaises(Problem, access, self.ep, "older")
            self.assertRaises(Problem, access, self.ep, "edition", "0" * 64)
            pending = deepcopy(self.ep)
            del pending["signatures"]["release"]
            self.assertRaises(Problem, access, pending)
            modified = deepcopy(self.ep)
            modified["draft"]["audioTag"] = "yue"
            self.assertRaises(Problem, access, modified)
            self.result["english"]["srt"] = "1" * 64
            self.assertRaises(Problem, access, self.ep)


if __name__ == "__main__":
    unittest.main()
