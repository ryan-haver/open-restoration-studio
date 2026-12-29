"""The human test register cannot count missing or duplicated observations."""

import sys
from pathlib import Path
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parent), *sys.path]):
    import human_preflight as testkit


class Preflight(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(zip(testkit.FIELDS, ("rev", "sha", *key, "unaided", "10", "yes", "yes", "no", "sample"),
                     strict=True))
            for key in testkit.schedule()
        ]

    def test_counterbalanced(self):
        self.assertEqual(len(self.rows), 120)
        self.assertEqual(testkit.score(self.rows, "rev", "sha"), 24)
        self.assertEqual(sum(row["view"] == "Easy" for row in self.rows[::12]), 5)

    def test_fails_closed(self):
        bad = self.rows.copy()
        for change in (dict(outcome="pending"), dict(stop="yes"), dict(edition_correct="no"),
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
