"""Exercise the Review importer with synthetic anamorphic PAL media."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from desk import media, practice
from desk.core import digest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "import_cut.py"


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required"
)
class PalReview(unittest.TestCase):
    def test_anamorphic_proxy_preserves_clicks_flashes_and_cues(self):
        import numpy as np

        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "receiving").mkdir()
            chart = root / "chart.mkv"
            chart.write_bytes(practice.build(root))
            captions = root / "chart.srt"
            captions.write_bytes(practice.CUES)
            source = root / "pal.mkv"
            media.ff(
                "-i",
                chart,
                "-vf",
                "scale=720:576,setsar=16/15",
                "-c:v",
                "mpeg2video",
                "-q:v",
                "3",
                "-c:a",
                "pcm_s16le",
                source,
                timeout=60,
            )
            original = digest(source)
            stream = media.info(["-i", source])
            self.assertEqual(stream["size"], [720, 576])
            self.assertEqual(stream["sar"], [16, 15])
            self.assertEqual(stream["aspect"], [4, 3])
            self.assertEqual(stream["fps"], [25, 1])

            def import_cut(dest, *options):
                return subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        TOOL,
                        source,
                        dest,
                        "--key",
                        "PAL",
                        "--title",
                        "Timing chart",
                        "--project",
                        "Calibration",
                        "--language",
                        "Signals",
                        "--english",
                        captions,
                        *options,
                    ],
                    stdin=subprocess.DEVNULL,
                    check=False,
                    capture_output=True,
                    timeout=90,
                )

            library = root / "library"
            result = import_cut(library)
            self.assertEqual(
                result.returncode, 0, result.stderr.decode(errors="replace")
            )
            catalog = json.loads((library / "catalog.json").read_bytes())["catalog"]
            cut = catalog["items"][0]
            self.assertEqual((cut["aspect"], cut["fps"]), ([4, 3], [25, 1]))
            self.assertEqual((cut["start"], cut["stop"], cut["pts"]), (0, 150, 0))
            self.assertEqual(
                [(r["in"], r["out"]) for r in cut["rows"]],
                [(400, 1800), (2400, 3800), (4400, 5800)],
            )
            args = ["-i", library / "review.mp4"]
            preview = media.info(args)
            self.assertEqual(preview["sar"], [1, 1])
            self.assertEqual(preview["aspect"], [4, 3])
            self.assertEqual(preview["fps"], [25, 1])
            # Decode the actual proxy. Measure flash luminance and click energy
            # independently of the cue table and the generated waveform.
            raw = media.ff(
                *args,
                "-map",
                "0:v:0",
                "-vf",
                "scale=320:240,crop=8:8:76:36",
                "-fps_mode",
                "passthrough",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "-",
                timeout=60,
            )
            flashes = np.frombuffer(raw, dtype=np.uint8).reshape(150, 64).mean(axis=1)
            self.assertEqual(
                np.flatnonzero(flashes > 230).tolist(),
                [10, 11, 12, 60, 61, 62, 110, 111, 112],
            )
            pcm = media.ff(
                *args,
                "-map",
                "0:a:0",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-f",
                "f32le",
                "-",
                timeout=60,
            )
            # AAC may carry trailing padding. Assess the six-second program only.
            audio = np.frombuffer(pcm, dtype="<f4")[:288000].reshape(150, 1920)
            energy = np.mean(audio**2, axis=1)
            self.assertGreater(float(energy.max()), 0)
            self.assertEqual(
                np.flatnonzero(energy > energy.max() / 10).tolist(), [10, 60, 110]
            )

            shortened = root / "short.mkv"
            media.ff(
                "-i",
                chart,
                "-an",
                "-frames:v",
                "149",
                "-c:v",
                "ffv1",
                shortened,
                timeout=60,
            )
            bad = root / "mismatched"
            refusal = import_cut(bad, "--variant", "Short", shortened)
            self.assertNotEqual(refusal.returncode, 0)
            self.assertIn(b"Different frame count", refusal.stderr)
            self.assertFalse(bad.exists())
            self.assertEqual(digest(source), original)
