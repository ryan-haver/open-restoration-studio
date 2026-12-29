# Detector calibration on paired, in-memory charts with absolute frame indices.

from contextlib import nullcontext
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless
from unittest.mock import patch

from desk import detail, inspection


def flat(value=100):
    return bytes([value]) * (64 * 32)


def flags(source, output):
    clock = dict(firstPTS=0, timebase=[1, 1000], fps=[25, 1])
    with patch.object(
        detail, "decoding", side_effect=[nullcontext(source), nullcontext(output)]
    ):
        report = detail.assess("source", clock, 13, len(source)+13, "out", (64, 32), [])
    return {item["kind"]: item for item in report["alerts"]}


class RankedWarnings(TestCase):
    @skipUnless(shutil.which("node"), "requires Node")
    def test_ranked_navigation_and_filter(self):
        subprocess.run(["node", Path(__file__).with_name("ranked-warnings.mjs")], check=True)

    def test_joined_shot_seams_use_absolute_frames(self):
        clock = dict(firstPTS=0, timebase=[1, 1000], fps=[25, 1])
        parts = [dict(a=10, b=1210, index=3), dict(a=1210, b=1212, index=3)]
        for source, rendered, expected in (
            ([100]*4, [100, 111, 100, 100], ("single-frame flash", 1209)),
            ([100]*4, [100, 100, 111, 100], ("single-frame flash", 1210)),
            ([80, 90, 100, 100], [80]*4, ("possible freeze", 1209)),
            ([100]*4, [100]*4, None),
        ):
            with patch.object(detail, "decoding", side_effect=[
                nullcontext(list(map(flat, values))) for values in (source, rendered)
            ]) as decode:
                result = list(detail.seam_alerts("source", clock, "joined", clock, 10, (64, 32), parts))
                self.assertEqual([(v["kind"], v["frame"]) for v in result],
                                 [expected] if expected else [])
                self.assertIn("joined", decode.call_args.args[0])
        parts[1]["index"] = 4
        self.assertEqual(list(detail.seam_alerts("source", clock, "joined", clock, 10, (64, 32), parts)), [])

    def test_flash_confined_to_stable_source(self):
        original = [flat()] * 3
        self.assertFalse(flags(original, original))
        for levels in ([100, 200, 100], [40, 60, 80], [100, 100, 200]):
            source = [flat(x) for x in levels]
            self.assertFalse(flags(source, source))
        self.assertNotIn("single-frame flash", flags(original, [flat(x) for x in (100,120,140)]))
        report = flags(original, [flat(), flat(140), flat()])
        self.assertEqual(report["single-frame flash"]["frame"], 14)

    def test_sparse_ink_and_combing(self):
        ink = bytearray(flat())
        for y in range(5, 25):
            ink[y * 64 + 42] = 0
        report = flags([ink], [flat()])
        thin = report["sparse line loss"]
        self.assertEqual((thin["frame"], thin["x"], thin["w"]), (13, 32, 32))
        self.assertFalse(flags([ink], [ink]))
        self.assertNotIn("new combing", flags([flat()], [ink]))
        comb = bytearray(flat())
        for y in range(8, 24, 2):
            comb[64*y+40:64*y+60] = bytes([210]) * 20
        marked = flags([flat()], [comb])["new combing"]
        self.assertEqual(marked["x"], 40)
        self.assertLessEqual(marked["x"] + marked["w"], 64)
        self.assertGreaterEqual(marked["score"], marked["threshold"])
        self.assertFalse(flags([comb], [comb]))

    def test_ranked_order_preserves_mandatory_frames(self):
        warnings = [
            dict(kind="fine lines", frame=25, score=.5, threshold=.25),
            dict(kind="luma jump", frame=35, score=.3, threshold=.05),
            dict(kind="possible freeze", frame=28, score=1, threshold=1),
            dict(kind="new black frame", frame=22, score=1, threshold=1),
            dict(kind="image change", frame=30),
        ]
        ep = dict(versions=dict(conform="c", sample="s"), draft=dict(ranges=[]))
        artifact = dict(clock=dict(frames=20), range=[20,40], warnings=warnings)
        results = dict(conform=dict(clock=dict(frames=100), suggested=[30]), sample=artifact)
        review = inspection.plan(ep, results)
        self.assertEqual(review["ranked"], [3, 2, 1, 0, 4])
        self.assertEqual(inspection.required_frames(review["rows"][0], artifact), {22,25,28})
        self.assertEqual(inspection.required_frames(review["rows"][1], artifact), {30,35})
