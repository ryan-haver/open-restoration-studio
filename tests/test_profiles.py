from pathlib import Path
import shutil
import tempfile
import unittest

from desk.media import ff
from desk.core import digest, Problem, record
from tools.export_profile import export


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires media tools"
)
class Derivatives(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.movie = self.d / "master.mkv"
        ff(
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=25:duration=0.4",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=sample_rate=48000:channel_layout=stereo:d=0.4",
            "-c:v",
            "ffv1",
            "-c:a",
            "pcm_s24le",
            self.movie,
        )
        doc = self.d / "manifest.json"
        record(
            doc,
            dict(
                format="restoration-studio-delivery-v1",
                frames=10,
                fps=[25, 1],
                sampleRate=48000,
                originalSamples=19200,
                files={
                    "master.mkv": {
                        "bytes": self.movie.stat().st_size,
                        "sha256": digest(self.movie),
                    }
                },
            ),
        )
        self.sha = digest(doc)

    def test_anamorphic_pal_delivery(self):
        from desk.media import info

        sub = self.d / "english.srt"
        sub.write_text("1\n00:00:00,040 --> 00:00:00,320\nCheck\n", encoding="utf8")
        folder = self.d / "pal"
        folder.mkdir()
        src = folder / "master.mkv"
        sidecar = folder / sub.name
        shutil.copyfile(sub, sidecar)
        ff(
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=720x576:rate=25:duration=0.4,setsar=16/15",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=sample_rate=48000:channel_layout=stereo:d=0.4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=421:sample_rate=48000:duration=0.4",
            "-i",
            sidecar,
            "-map",
            "0",
            "-map",
            "1",
            "-map",
            "2",
            "-map",
            "3",
            "-c:s",
            "srt",
            "-c:v",
            "ffv1",
            "-c:a",
            "pcm_s24le",
            src,
        )
        doc = folder / "manifest.json"
        record(
            doc,
            dict(
                format="restoration-studio-delivery-v1",
                frames=10,
                fps=[25, 1],
                sampleRate=48000,
                originalSamples=19200,
                files={
                    p.name: dict(bytes=p.stat().st_size, sha256=digest(p))
                    for p in (src, sidecar)
                },
            ),
        )
        result = export(folder, digest(doc), self.d / "converted", "mxf")
        self.assertEqual(result["encoder"], "mpeg2video")
        saved = info(["-i", self.d / "converted" / result["video"]])
        self.assertEqual(saved["aspect"], [4, 3])
        self.assertEqual(saved["size"], [720, 576])
        self.assertEqual(saved["sar"], [16, 15])
        self.assertEqual(len(result["audio"]), 2)
        self.assertNotEqual(result["audio"][0]["pcm24"], result["audio"][1]["pcm24"])
        self.assertEqual(result["files"]["english.srt"], digest(sub))

    def test_embedded_forced_text(self):
        from desk.media import embedded, info
        from desk.srt import entries

        sub = self.d / "fixture.srt"
        sub.write_text(
            "1\n00:00:00,040 --> 00:00:00,320\n日本語 & test\n", encoding="utf8"
        )
        movie = self.d / "subtitle.mkv"
        ff(
            "-i",
            self.movie,
            "-i",
            sub,
            "-map",
            "0",
            "-map",
            "1",
            "-c",
            "copy",
            "-disposition:s:0",
            "forced",
            movie,
        )
        meta = info(["-i", movie])
        self.assertTrue(meta["subs"][0]["forced"] and meta["subs"][0]["text"])
        out = self.d / "output.srt"
        self.assertEqual(embedded(["-i", movie], 0, out), 1)
        self.assertEqual(list(entries(out)), [(40, 320, "日本語 & test")])

    def test_optional_repairs_keep_frames(self):
        from desk.treatments import REPAIRS
        from desk.features import inspect

        for name in inspect()["repairs"]:
            with self.subTest(filter=name):
                rows = ff(
                    "-i",
                    self.movie,
                    "-map",
                    "0:v:0",
                    "-vf",
                    REPAIRS[name],
                    "-fps_mode",
                    "passthrough",
                    "-f",
                    "framehash",
                    "-",
                )
                self.assertEqual(
                    sum(not line.startswith(b"#") for line in rows.splitlines()), 10
                )

    def test_automation_and_polarity(self):
        from desk.sound import duck_envelope, phase_stats, correlation
        import numpy as np

        events = [(4000, 9000), (8000, 10000)]
        total = duck_envelope(0, 24000, events, 6)
        chunks = np.concatenate(
            [duck_envelope(a, b, events, 6) for a, b in [(0, 6000), (6000, 24000)]]
        )
        self.assertTrue(np.array_equal(total, chunks))
        self.assertAlmostEqual(float(total[8800, 0]), 10 ** (-6 / 20), places=6)
        self.assertEqual(total[0, 0], total[-1, 0])
        self.assertEqual(correlation(phase_stats([[1, -1], [-1, 1]])), -1)
        self.assertIsNone(correlation(phase_stats([[0, 0]])))

    def test_readback(self):
        for profile in (
            "preservation",
            "screening",
            "editing",
            "dnxhr",
            "mxf",
            "frames",
        ):
            with self.subTest(profile=profile):
                receipt = export(self.d, self.sha, self.d / profile, profile)
                self.assertEqual(receipt["clock"]["frames"], 10)
                self.assertIn("track-01.wav", receipt["files"])
                self.assertFalse(receipt["approved"])

    def test_refuse_changed_file(self):
        self.movie.write_bytes(b"changed")
        with self.assertRaises(Problem):
            export(self.d, self.sha, self.d / "out", "editing")
        self.assertFalse((self.d / "out").exists())
