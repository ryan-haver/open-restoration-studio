"""Take decision isolation, pickup holds and sample placement."""

from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from desk import casting, dialogue, sound
from desk.media import ff
from desk.core import Problem, code, encode


class DenoiseTiming(TestCase):
    def test_flush_noise_filter_and_restore_both_boundary_samples(self):
        for count in (481, 48025):
            signal = (
                rf"aevalsrc=if(eq(n\,0)+eq(n\,{count - 1})\,0.96\,"
                r"0.001*sin(1770*n)):s=48000:d=2"
            )
            filters = sound.voice_filters({"noise": 12})
            data = np.frombuffer(
                ff(
                    "-f", "lavfi", "-i", signal, "-af",
                    f"atrim=end_sample={count},{filters}", "-f", "f32le", "pipe:1",
                ),
                dtype="<f4",
            )
            self.assertEqual(len(data), count)
            self.assertEqual(np.flatnonzero(np.abs(data) > 0.5).tolist(), [0, count - 1])
            if count > 10000:
                self.assertLess(data[5000:-5000].std(), 0.00065)
        for invalid in (-1, 13, True):
            with self.assertRaises(Problem):
                dialogue.voice_effects({"A": {"noise": invalid}}, {"A"})


class TakeReview(TestCase):
    def setUp(self):
        self.st = Mock()
        self.st.invalidate.side_effect = dialogue.invalidate
        self.st.results.return_value = {"conform": {"clock": {"end": 5000}}}
        self.line = {"id": code(), "in": 1000, "out": 2000, "speaker": "A", "kind": "dialogue"}
        self.job = code()
        self.d = {
            **casting.defaults(),
            "mode": "manual",
            "cues": [self.line],
            "cast": {"A": {"kind": "actor"}},
        }
        self.ep = {
            "id": code(), "draft": self.d, "signatures": {"mix": {}, "release": {}},
            "versions": dict(language=code(), render=code(), conform=code(), mix=code(), master=code()),
        }
        self.take = {
            "cue": self.line["id"], "file": "take-0.wav", "sha": "a" * 64,
            "kind": "recorded", "basis": casting.line_basis(self.ep, self.line),
            "profile": {"credit": "A", "scope": "release"}, "samples": 48000, "clipped": False,
        }
        self.record = {
            "id": self.job, "kind": "take", "state": "done", "episode": self.ep["id"],
            "result": encode({"takes": [self.take]}),
        }
        self.st.job.return_value = self.record
        self.st.result_rows.return_value = [self.record]
        self.request = dict(job=self.job, cue=self.line["id"], reviewer="Director", heard=True)
        approval = patch.object(casting, "work_ready")
        approval.start()
        self.addCleanup(approval.stop)

    def review(self, **args):
        dialogue.actions(self.st, self.ep, self.st.results(), self.request | args, "reviewTake")

    def choose(self, **args):
        casting.choose_take(self.st, self.ep, self.request | args)

    def test_review_keeps_audio_and_holds_block_approval(self):
        self.choose()
        proof = casting.proof(self.ep)
        self.review(rating=4, pickup=False, comment="Clear voice")
        self.assertEqual(casting.proof(self.ep), proof)
        self.assertNotIn("release", self.ep["signatures"])
        self.assertIn("mix", self.ep["signatures"])
        self.review(rating=2, pickup=True, comment="Gentler end")
        self.assertTrue(casting.selected_pickup(self.d))
        self.assertNotIn("mix", self.ep["signatures"])
        self.assertNotIn("mix", self.ep["versions"])
        self.assertEqual(self.d["selected"][self.line["id"]]["job"], self.job)
        with self.assertRaisesRegex(Problem, "pickup"):
            self.choose()
        with self.assertRaisesRegex(Problem, "pickup"):
            casting.sign(self.ep, {"complete": True}, {})
        self.review(pickup=False)
        self.assertFalse(casting.selected_pickup(self.d))
        self.assertNotIn("takeReviews", self.d)

    def test_reject_ambiguous_notes_and_unrelated_jobs(self):
        for item in (dict(rating=6), dict(rating=True), dict(comment="x"*481), dict(pickup=True),
                     dict(pickup=1), dict(rating=3, reviewer=""), dict(cue=code())):
            with self.subTest(item=item), self.assertRaises(Problem):
                self.review(**({"pickup": False} | item))
        self.record["episode"] = code()
        with self.assertRaises(Problem):
            self.review(rating=5, pickup=False)
        self.record["episode"] = self.ep["id"]
        self.ep["versions"]["language"] = code()
        with self.assertRaises(Problem):
            self.review(rating=5, pickup=False)
        self.st.update.assert_not_called()

    def test_sample_residuals_and_retimed_take_identity(self):
        with self.assertRaisesRegex(Problem, "two minutes"):
            self.choose(offset=120000, offsetExtra=1)
        self.choose(offsetExtra=47, trimExtra=17, tailExtra=29)
        selected = self.d["selected"][self.line["id"]]
        self.assertEqual((selected["start"], selected["samples"], selected["fitMs"]), (48047, 47954, 1))
        self.ep["versions"]["language"] = code()
        self.assertRaises(Problem, self.choose)
        selected["recordingBasis"] = selected["basis"]
        selected["basis"] = casting.line_basis(self.ep, self.line)
        self.choose(offsetExtra=-47)
        selected = self.d["selected"][self.line["id"]]
        self.assertEqual(selected["recordingBasis"], self.take["basis"])
        self.assertEqual(selected["start"], 47953)
        self.assertNotIn("trimExtra", selected)
        self.assertEqual(casting.spec_inputs(self.st, self.ep, "mix"), {})
        self.assertEqual(casting.recording_basis(self.d, self.line, code(), fallback="new"), "new")
        for item in (dict(offsetExtra=48), dict(offsetExtra=-48), dict(tailExtra=-1),
                     dict(trimExtra=0.5), dict(offset=-1000, offsetExtra=-1)):
            with self.subTest(item=item), self.assertRaises(Problem):
                self.choose(**item)
