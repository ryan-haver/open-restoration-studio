"""Check the built-in timing exercise, including a failed transaction and restart."""

from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desk import cadence, language, media, practice
from desk.core import Problem, code, digest, encode
from desk.store import Store


class Practice(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.st = Store(self.root)
        self.addCleanup(lambda: self.st.close())

    def test_no_stale_release_on_the_board(self):
        setup = self.st.setup_project(dict(name="Series", mode="manual", language="English",
                                           episode="First", requestId=code()))
        e = self.st.get(setup["episode"])
        e["versions"]["master"] = code()
        e["signatures"]["release"] = {"verification": "legacy"}
        with self.st.db:
            self.st.sql("UPDATE episodes SET data=? WHERE id=?", encode(e), e["id"])
        for row in (self.st.get(e["id"]), self.st.overview()["episodes"][0]):
            self.assertNotIn("release", row["signatures"])
            self.assertNotIn("master", row["versions"])

    def test_episode_retry_survives_restart(self):
        project = self.st.project(dict(name="Series", mode="manual", language="English"))["id"]
        request = dict(name="Pilot", requestId=code())
        first = self.st.episode(project, request)
        self.st.close()
        self.st = Store(self.root)
        self.assertEqual(first["id"], self.st.episode(project, request)["id"])
        with self.assertRaises(Problem):
            self.st.episode(project, dict(request, name="Changed"))
        self.assertNotEqual(first["id"], self.st.episode(project, dict(request, requestId=code()))["id"])
        self.assertEqual(len(self.st.overview()["episodes"]), 2)

    def test_setup_is_atomic_and_repeatable(self):
        data = dict(name="Series", mode="manual", language="Cantonese",
                    episode="   ", requestId=code())
        with self.assertRaises(Problem):
            self.st.setup_project(data)
        self.assertEqual(self.st.overview()["projects"], [])
        data["episode"] = "First"
        first = self.st.setup_project(data)
        self.st.close()
        self.st = Store(self.root)
        self.assertEqual(self.st.setup_project(data), first)
        with self.assertRaises(Problem):
            self.st.setup_project(dict(data, episode="Other"))
        batch = self.st.setup_project(dict(data, requestId=code(), fromInbox=True))
        self.assertNotIn("episode", batch)
        board = self.st.overview()
        self.assertEqual(len(board["projects"]), 2)
        self.assertEqual([e["id"] for e in board["episodes"]], [first["episode"]])

    def test_rollback_exposes_no_half_created_project(self):
        prior = self.st.project(
            dict(name="Original", mode="manual", language="English")
        )
        unrelated = self.root / "assets" / "prior"
        unrelated.write_bytes(b"preserve")
        with patch.object(self.st, "update", side_effect=OSError("test write failure")):
            self.assertRaises(OSError, practice.create, self.st, b"test")
        self.assertEqual(self.st.overview()["projects"], [prior])
        self.assertEqual(self.st.overview()["episodes"], [])
        self.assertEqual(self.st.sql("SELECT COUNT(*) FROM assets").fetchone()[0], 0)
        self.assertIsNone(practice.existing(self.st))
        self.assertEqual(list((self.root / "assets").iterdir()), [unrelated])
        self.assertEqual(unrelated.read_bytes(), b"preserve")

    def test_reopen_does_not_edit_or_duplicate(self):
        first = practice.create(self.st, b"test source")
        self.assertEqual(practice.create(self.st, b"another"), first)
        self.st.close()
        self.st = Store(self.root)
        self.assertEqual(practice.existing(self.st), first)
        self.assertEqual(len(self.st.view(first["id"])["assets"]), 2)
        self.assertEqual(len(self.st.overview()["episodes"]), 1)
        self.assertFalse(first["signatures"])
        self.assertFalse(first["versions"])

    @unittest.skipUnless(
        which("ffmpeg") and which("ffprobe"), "FFmpeg required for the chart"
    )
    def test_exact_cadence_cuts_pulses_and_subtitles(self):
        import numpy as np

        e = practice.create(self.st, practice.build(self.root))

        def asset(role):
            a = self.st.data("assets", e["practice"][role])
            f = self.root / "assets" / a["file"]
            self.assertEqual(digest(f), a["sha"])
            return f

        path = asset("source")
        args = ["-i", path]
        clock = media.clock(args, media.info(args))
        self.assertEqual(
            (clock["frames"], clock["fps"], clock["audioSamples"]),
            (150, [25, 1], 288000),
        )
        self.assertEqual(cadence.scene_cuts(path, clock), ([50, 100], False))
        lines = language.parse_srt(asset("english"), clock)
        self.assertEqual(
            [(x["in"], x["out"]) for x in lines],
            [(400, 1800), (2400, 3800), (4400, 5800)],
        )
        raw = media.ff(
            *args, "-map", "0:v:0", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"
        )
        video = np.frombuffer(raw, dtype=np.uint8).reshape(150, 240, 320, 3)
        audio = np.frombuffer(
            media.ff(*args, "-map", "0:a:0", "-f", "s16le", "-"), dtype="<i2"
        )
        pulses = np.max(np.abs(audio.reshape(150, -1)), axis=1)
        self.assertEqual(np.flatnonzero(pulses).tolist(), [10, 60, 110])
        flashes = np.min(video[:, 40, 80, :], axis=1)
        self.assertEqual(
            np.flatnonzero(flashes > 240).tolist(),
            [10, 11, 12, 60, 61, 62, 110, 111, 112],
        )
        orange = (video[:, 120, :, 0] > 225) & (video[:, 120, :, 1] < 195)
        self.assertTrue(np.all(np.sum(orange, axis=1) == 20))
        x = np.argmax(orange, axis=1)
        for start, direction in ((0, 1), (50, -1), (100, 1)):
            segment = x[start : start + 50]
            self.assertTrue(np.array_equal(segment[::2], segment[1::2]))
            self.assertTrue(np.all(np.diff(segment[::2]) == direction * 10))
        self.assertFalse(any((self.root / "receiving").iterdir()))


if __name__ == "__main__":
    unittest.main()
