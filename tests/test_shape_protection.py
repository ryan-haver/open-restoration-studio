# Shared region geometry, conventional corrections, and spatial-provider output.

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from desk import detail, picture, regions
from desk.core import Problem, digest
from desk.media import ff


class Shapes(unittest.TestCase):
    def test_distant_shape_preserves_feather(self):
        box = dict(x=4, y=4, w=10, h=10, feather=4)
        ellipse = dict(x=48, y=4, w=10, h=10, ellipse=True)
        def sample(areas):
            return regions.mask(areas, 0, (64, 32), (96, 64)).crop((0, 0, 48, 50)).tobytes()
        self.assertTrue(picture.shaped(box))
        self.assertEqual(sample([box]), sample([box, ellipse]))

    def setUp(self):
        self.region = dict(
            x=4, y=8, w=32, h=32,
            polygon=[[0, 0], [31, 0], [0, 31]],
            keys=[
                dict(frame=0, x=4, y=8, w=32, h=32),
                dict(frame=4, x=44, y=8, w=32, h=32),
            ],
        )

    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_polygon_input(self):
        subprocess.run(["node", Path(__file__).with_name("polygon-input.mjs")], check=True)

    def test_shape_keys(self):
        end = self.region["keys"][-1]
        end["polygon"] = [[0,0],[31,0],[24,31]]
        r = regions.track(self.region,96,64,0,5)
        self.assertEqual(regions.at(r,2)["polygon"], [[0,0],[31,0],[12,31]])
        frame = regions.mask([r],2,(96,64),(96,64))
        self.assertEqual(frame.getpixel((36,39)),255)
        self.assertEqual(frame.getpixel((24,39)),0)
        self.assertEqual(regions.mask([r],4,(96,64),(96,64)).getpixel((68,39)),255)
        end["polygon"] = [[0,0],[31,0],[31,31],[0,31]]
        with self.assertRaises(Problem):
            regions.track(self.region,96,64,0,5)
        end["polygon"] = [[0,0],[0,31],[31,0]]
        with self.assertRaisesRegex(Problem,"frame 2"):
            regions.track(self.region,96,64,0,5)
        end["frame"] = 40000
        with self.assertRaisesRegex(Problem,"frame 20000"):
            regions.track(self.region,96,64,0,40001)

    def test_shot_settings(self):
        from types import SimpleNamespace
        from desk.treatments import review_shots, repair_graph

        ep = dict(draft=dict(treatment="scale"))
        results = dict(conform=dict(clock=dict(frames=5), localSize=[96,64]))
        st = SimpleNamespace(providers={})
        base = dict(first=0, end=5, use="grade")
        for change in (dict(grade=dict(gamma=500)), dict(use="scratch")):
            with self.assertRaises(Problem):
                review_shots(ep, results, dict(ranges=[base | change]), st)
        shot = base | dict(grade=dict(gamma=115), areas=[self.region])
        review_shots(ep, results, dict(ranges=[shot]), st)
        saved = ep["draft"]["ranges"][0]
        self.assertIn("gamma=1.15", repair_graph("grade", saved))
        self.assertEqual(saved["areas"][0]["polygon"], self.region["polygon"])

    def test_shape_validation(self):
        for change in (
            dict(polygon=[[0, 0], [1, 1], [0, 1], [1, 0]]),
            dict(polygon=[[0, 0], [2, 2], [1, 1]]),
            dict(polygon=[[0, 0], [1, 1], [1, 1]]),
            dict(polygon=[[0, 0], [0, 2], [96, 60]]),
            dict(polygon=[]),
            dict(ellipse=True),
            dict(retain=101),
            dict(retain=0),
        ):
            with self.subTest(change=change), self.assertRaises(Problem):
                regions.track(self.region | change, 96, 64, 0, 5)

    def test_scale_feather_and_union(self):
        ellipse = dict(x=0, y=0, w=32, h=32, ellipse=True, feather=6, retain=50)
        region = regions.track(ellipse, 96, 64, 0, 5)
        plane = regions.mask([region], 0, (96, 64), (192, 192))
        self.assertEqual(plane.getpixel((32, 48)), 128)
        self.assertEqual(plane.getpixel((0, 0)), 0)
        self.assertGreater(plane.getpixel((64, 48)), 0)
        self.assertEqual(plane.getpixel((76, 48)), 0)
        layers = [region, self.region]
        first = regions.mask(layers, 0, (96, 64), (96, 64))
        second = regions.mask(layers[::-1], 0, (96, 64), (96, 64))
        self.assertEqual(first.tobytes(), second.tobytes())
        self.assertEqual(first.getpixel((12, 16)), 255)
        self.assertEqual(first.getpixel((33, 36)), 0)

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires media tools"
    )
    def test_local_scratch_repair_and_bounded_grade(self):
        from desk.features import inspect
        from desk.treatments import grade

        filters = inspect()["repairs"]
        if not {"scratch", "grade"} <= set(filters):
            self.skipTest("requires FFmpeg median and eq")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref = root / "scratches.mkv"
            ff(
                "-f", "lavfi", "-i",
                "color=0x404040:s=96x64:r=25:d=0.2,"
                "drawbox=x=24:y=0:w=1:h=64:c=white:t=fill,"
                "drawbox=x=70:y=0:w=1:h=64:c=white:t=fill",
                "-c:v", "ffv1", "-g", "1", ref,
            )
            clock = dict(fps=[25, 1], firstPTS=0, timebase=[1, 1000], aspect=[3, 2])
            mask = dict(x=16, y=0, w=16, h=64, feather=0)
            shot = dict(first=0, end=5, areas=[mask])
            for mode in ("scratch", "grade"):
                if mode == "grade":
                    shot["grade"] = grade(dict(brightness=10, contrast=100))
                seg = root / (mode + ".h264")
                part = dict(a=0, b=5, use=mode, shot=shot)
                picture.encode_part(
                    dict(episode=dict(draft={})), part, seg, ref, clock,
                    (96, 64), (96, 64), None, "bt709",
                )
                pixels = ff("-i", seg, "-pix_fmt", "gray", "-f", "rawvideo", "-")
                self.assertEqual(len(pixels), 5 * 96 * 64)
                for frame in range(5):
                    row = (frame * 64 + 30) * 96
                    self.assertGreater(pixels[row + 70], 225)
                    self.assertAlmostEqual(pixels[row + 18], 64, delta=8)
                    if mode == "scratch":
                        self.assertAlmostEqual(pixels[row + 24], 64, delta=8)
                        self.assertAlmostEqual(pixels[row + 50], 64, delta=8)
                    else:
                        self.assertGreater(pixels[row + 50], 78)

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires media tools"
    )
    def test_both_render_paths_follow_source_frame(self):
        # Synthetic all-white correction and deterministic RGB stand-in. Inspect
        # only the shape compositing, without invoking an optional trained model.
        class White:
            def enhance(self, method, raw):
                return bytes([255]) * len(raw)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = root / "assets"
            assets.mkdir()
            ref, artist = root / "reference.mkv", assets / "correction.mkv"
            for color, path in [("black", ref), ("white", artist)]:
                ff(
                    "-f", "lavfi", "-i", f"color={color}:s=96x64:r=25:d=0.2",
                    "-c:v", "ffv1", "-g", "1", path,
                )
            spec = dict(
                root=tmp, episode=dict(draft=dict(strength=75)),
                corrections=dict(src=dict(file=artist.name, sha=digest(artist))),
            )
            clock = dict(fps=[25, 1], firstPTS=0, timebase=[1, 1000], aspect=[3, 2])
            protected = regions.track(self.region, 96, 64, 0, 5)
            shot = dict(areas=[protected], first=0, end=5, replacement="src")
            for mode in ("artist", "anime6b"):
                seg = root / (mode + ".h264")
                part = dict(a=1, b=5, use=mode, shot=shot)
                picture.encode_part(
                    spec, part, seg, ref, clock, (96, 64), (96, 64), White(), "bt709"
                )
                frames = ff("-i", seg, "-pix_fmt", "gray", "-f", "rawvideo", "-")
                self.assertEqual(len(frames), 4 * 96 * 64)
                for i in range(4):
                    start = i * 96 * 64
                    x = 14 + i * 10
                    with self.subTest(mode=mode, index=i):
                        self.assertLess(frames[start + 16 * 96 + x + 6], 18)
                        self.assertGreater(frames[start + 32 * 96 + x + 24], 160)
                        self.assertGreater(frames[start + 16 * 96 + x - 6], 160)
                proof = detail.assess(ref, clock, 1, 5, seg, (96, 64), [protected])
                self.assertEqual(proof["scanned"], 4)
                self.assertFalse(any(x["kind"] == "protected detail" for x in proof["alerts"]))
