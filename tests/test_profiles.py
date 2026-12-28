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
