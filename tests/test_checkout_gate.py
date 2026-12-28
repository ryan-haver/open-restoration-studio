"""Check release preflight and receipt behavior without launching nested suites."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parent), *sys.path]):
    import check_checkout as runner


class CheckoutGate(unittest.TestCase):
    def test_missing_skipped_and_duplicate_view_receipts_fail(self):
        rows = [[v, "manual", "language", "passed"] for v in ("Easy", "Advanced")]
        runner.check_views(rows, {"language"})
        for bad in (None, rows[:1], rows * 2, rows[:1] * 2, [rows[0], rows[1][:3] + ["skipped"]]):
            with self.assertRaises(RuntimeError):
                runner.check_views(bad, {"language"})

    def test_both_review_views_required(self):
        cases = [
            [view, "manual", task, "passed"]
            for view in ("Easy", "Advanced")
            for task in ("navigate and loop", "filtered keyboard boundaries", "switch while looping")
        ]
        runner.check_evidence({"test": "chrome-review", "actions": cases})
        for rows in (None, cases[:3], cases + cases[:1], cases[1:] + cases[:1],
                     [row[:3] + ["skipped"] for row in cases]):
            with self.assertRaises(RuntimeError):
                runner.check_evidence({"test": "chrome-review", "actions": rows})

    def check_run(self, before, after, require_clean=True):
        with TemporaryDirectory() as d:
            out = Path(d) / "receipt"
            args = ["check_checkout.py", "--out", str(out)]
            if require_clean:
                args.append("--require-clean")
            with (
                patch.object(sys, "argv", args),
                patch.object(runner, "source", side_effect=[before, after]),
                patch.object(runner, "checks", return_value=[("unit", [], False)]),
                patch.object(runner, "exercise", return_value={"test": "unit"}) as run,
                redirect_stderr(io.StringIO()),
            ):
                code = runner.main()
            receipt = json.loads((out / "checkout.json").read_bytes())
            self.assertEqual(receipt["source"], before)
            self.assertIs(receipt["requireClean"], require_clean)
            self.assertIs(receipt["passed"], code == 0)
            return code, run.call_count

    def test_unversioned_or_dirty_release_never_starts(self):
        for source in [
            {"commit": None, "clean": None},
            {"commit": "a" * 40, "clean": False},
        ]:
            with self.subTest(source=source):
                self.assertEqual(self.check_run(source, source), (1, 0))

    def test_changed_commit_or_new_edits_fail_after_execution(self):
        clean = {"commit": "a" * 40, "clean": True}
        for current in [dict(clean, clean=False), dict(clean, commit="b" * 40)]:
            with self.subTest(current=current):
                self.assertEqual(self.check_run(clean, current), (1, 1))

    def test_clean_release_and_local_development(self):
        clean = {"commit": "a" * 40, "clean": True}
        dirty = dict(clean, clean=False)
        self.assertEqual(self.check_run(clean, clean), (0, 1))
        self.assertEqual(self.check_run(dirty, dirty, require_clean=False), (0, 1))

    def test_release_gate_requires_each_group_once_per_browser(self):
        browsers = ["chrome", "msedge"]
        rows = [{"test": label} for label, _, _ in runner.checks(browsers, True, True)]
        runner.check_groups(rows, browsers)
        for i, group in enumerate(rows):
            with self.subTest(missing=group["test"]), self.assertRaises(RuntimeError):
                runner.check_groups(rows[:i] + rows[i + 1 :], browsers)
        with self.assertRaises(RuntimeError):
            runner.check_groups(rows + rows[:1], browsers)

    def test_suite_requires_complete_evidence(self):
        groups = [label for label, _, _ in runner.checks(["chrome"], True, True)]
        self.assertEqual(len(groups), 14)
        self.assertIn("picture_cases", groups)
        self.assertIn("dialogue_cases", groups)
        self.assertIn("chrome-review", groups)
        for row in [
            {"test": "desk_proofs", "workerChecks": ["exclusive writer"]},
            {
                "test": "desk_regression",
                "readback": True,
                "leadMs": 200,
                "shutdownHeld": False,
            },
            {
                "test": "chrome-practice",
                "layouts": 45,
                "journeys": 1,
                "errors": 0,
                "completeWidths": False,
            },
            {
                "test": "chrome-practice",
                "layouts": 45,
                "journeys": 1,
                "errors": 0,
                "completeWidths": True,
                "screens": ["practice-start"],
            },
            {"test": "clock", "frameRates": 5},
            {"test": "picture_alignment", "modes": ["film"]},
            {"test": "picture_cases", "verifiedFrames": 200, "reusedNeighbors": False},
            {
                "test": "dialogue_cases",
                "manual": True,
                "unresolvedStopped": True,
                "invalidated": False,
            },
            {"test": "unit", "ran": 20, "skipped": 1, "expectedFailures": 0},
            {"test": "master_cases", "outputs": ["picture", "english"]},
            {"test": "chrome-projects", "layouts": 0, "journeys": 4, "errors": 0},
            {"test": "profiles", "result": {"teamProfiles": []}},
        ]:
            with self.subTest(test=row["test"]):
                self.assertRaises(RuntimeError, runner.check_evidence, row)
