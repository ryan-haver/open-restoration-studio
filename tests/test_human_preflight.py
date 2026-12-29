"""The human test register cannot count missing or duplicated observations."""

import sys
from pathlib import Path
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parent), *sys.path]):
    import human_preflight as testkit
    import human_media


class Preflight(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(zip(testkit.FIELDS, ("rev", "sha", *key, "unaided", "10", "yes", "yes", "no", "sample"),
                     strict=True))
            for key in testkit.schedule()
        ]

    def test_generated_kit_and_overwrite_refusal(self):
        from tempfile import TemporaryDirectory
        import hashlib
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "kit"
            hashes = human_media.build(dest)
            self.assertEqual(set(hashes), {"chart.mkv", "chart.srt", "dry.wav"})
            with self.assertRaises(FileExistsError):
                human_media.build(dest)
            for name, digest in hashes.items():
                self.assertEqual(hashlib.sha256((dest / name).read_bytes()).hexdigest(), digest)

    def test_counterbalanced(self):
        self.assertEqual(len(self.rows), 120)
        self.assertEqual(testkit.score(self.rows, "rev", "sha"), 24)
        self.assertEqual(sum(row["view"] == "Easy" for row in self.rows[::12]), 5)

    def test_fails_closed(self):
        bad = self.rows.copy()
        for change in ({None: ["stop=yes"]}, dict(evidence=None), dict(outcome="pending"), dict(stop="yes"), dict(edition_correct="no"),
                       dict(release_correct="no"), dict(evidence=""), dict(seconds=""),
                       dict(revision="other"), dict(receipt="other")):
            bad[0] = self.rows[0] | change
            with self.subTest(change=change), self.assertRaises(ValueError):
                testkit.score(bad, "rev", "sha")
        for damaged in (self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                testkit.score(damaged, "rev", "sha")

    def test_do_not_average_away_subgroup_failures(self):
        self.rows[0]["outcome"] = "assisted"
        self.assertEqual(testkit.score(self.rows, "rev", "sha"), 24)
        self.rows[18]["outcome"] = "failed"
        with self.assertRaisesRegex(ValueError, "new/Easy/intake"):
            testkit.score(self.rows, "rev", "sha")

    def test_checkout_must_match_and_be_complete(self):
        head = {"clean": True, "commit": "abc"}
        data = dict(format="restoration-studio-checkout-v1", technicalOnly=True, requireClean=True,
                    suite=True, passed=True, source=head, finished="then", checks=[])
        with self.assertRaises(ValueError):
            testkit.verify(data, dict(head, commit="other"))
        with self.assertRaises(ValueError):
            testkit.verify(data, dict(head, clean=False))
        with self.assertRaises(RuntimeError):
            testkit.verify(data, head)
