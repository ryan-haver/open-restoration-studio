import shutil
import subprocess
import unittest

from desk.regions import track, at, expression
from desk.core import Problem


class Motion(unittest.TestCase):
    def setUp(self):
        self.shape = dict(x=2, y=3, w=4, h=6)
        self.keys = [
            dict(self.shape, frame=10),
            dict(self.shape, frame=14) | {"x": 10},
            dict(self.shape, frame=16),
        ]
        self.r = track(dict(self.shape, keys=self.keys), 16, 16, 10, 20)

    def test_interpolation(self):
        self.assertEqual(
            [at(self.r, i)["x"] for i in range(10, 18)], [2, 4, 6, 8, 10, 6, 2, 2]
        )
        for keys in [self.keys[::-1], self.keys * 2, [dict(self.shape, frame=20)]]:
            with self.assertRaises(Problem):
                track(dict(self.shape, keys=keys), 16, 16, 10, 20)

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_real_blend(self):
        for feather in [0, 2]:
            expr = expression([dict(self.r, feather=feather)], 11, (16, 16), (16, 16))
            pixels = subprocess.check_output(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=black:s=16x16:r=25:d=0.24,format=yuv444p",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=white:s=16x16:r=25:d=0.24,format=yuv444p",
                    "-filter_complex",
                    f"blend=all_expr='{expr}'",
                    "-pix_fmt",
                    "yuv444p",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            self.assertEqual(len(pixels), 6 * 768)
            for i in range(6):
                row = pixels[i * 768 + 64 : i * 768 + 80]
                x = at(self.r, 11 + i)["x"]
                self.assertEqual(
                    [j for j, v in enumerate(row) if v == 235], list(range(x, x + 4))
                )
                self.assertEqual(row[x - 1] > 16, bool(feather))
