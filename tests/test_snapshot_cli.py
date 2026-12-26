"""Rehearse the documented Projects backup CLI on disposable practice media."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from desk import cadence, language, media, practice
from desk.core import digest
from desk.store import Store

TOOL = Path(__file__).resolve().parents[1] / "tools" / "workspace_snapshot.py"


class WorkspaceRecovery(unittest.TestCase):
    def snapshot(self, *args, reject=False):
        result = subprocess.run(
            [sys.executable, "-B", TOOL, *args],
            stdin=subprocess.DEVNULL,
            check=False,
            capture_output=True,
            timeout=60,
        )
        if reject:
            self.assertNotEqual(result.returncode, 0)
            return
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        return json.loads(result.stdout)

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required"
    )
    def test_restore_with_original_offline(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            live = parent / "live"
            archive = parent / "snapshot.zip"
            dest = parent / "recovered"
            live.mkdir()
            st = Store(live)
            try:
                original = practice.create(st, practice.build(live))
                expected = {
                    role: st.data("assets", key)["sha"]
                    for role, key in original["practice"].items()
                }
            finally:
                st.close()

            proof = self.snapshot(
                "create", "--production-root", live, "--bundle", archive
            )
            # Make the original workspace unavailable before verifying and restoring.
            self.assertEqual(live.resolve().parent, parent)
            live.rename(parent / "offline")
            self.assertEqual(self.snapshot("verify", "--bundle", archive), proof)
            sha = digest(archive)
            self.assertEqual(proof["sha256"], sha)
            restore = ("restore", "--bundle", archive, "--target", dest, "--sha256")
            self.snapshot(*restore, "0" * 64, reject=True)
            self.assertFalse(dest.exists())
            self.assertEqual(
                self.snapshot(*restore, sha), {"episodes": 1, "approved": 0}
            )
            db = dest / "production.sqlite3"
            before = digest(db)
            self.snapshot(*restore, sha, reject=True)
            self.assertEqual(digest(db), before)

            st = Store(dest)
            try:
                ep = practice.existing(st)
                self.assertEqual(ep["id"], original["id"])
                self.assertEqual(ep["practice"], original["practice"])
                self.assertFalse(ep["signatures"])
                paths = {}
                for role, key in ep["practice"].items():
                    path = dest / "assets" / st.data("assets", key)["file"]
                    self.assertEqual(digest(path), expected[role])
                    paths[role] = path
                args = ["-i", paths["source"]]
                clock = media.clock(args, media.info(args))
                self.assertEqual(clock["frames"], 150)
                self.assertEqual(clock["audioSamples"], 288000)
                self.assertEqual(
                    cadence.scene_cuts(paths["source"], clock), ([50, 100], False)
                )
                rows = language.parse_srt(paths["english"], clock)
                self.assertEqual(
                    [(r["in"], r["out"]) for r in rows],
                    [(400, 1800), (2400, 3800), (4400, 5800)],
                )
            finally:
                st.close()
            self.assertEqual(digest(archive), sha)
