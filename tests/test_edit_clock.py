"""Subtitle import, presentation boundaries and studio sample counts."""

from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desk import language
from desk.casting import fit_ms
from desk.master import anchors
from desk.core import Problem, mix_samples
from desk.language import aligned_ass, ass_edge, first_picture, output_ass, parse_srt


class EditClock(unittest.TestCase):
    def test_srt_separators(self):
        with TemporaryDirectory() as folder:
            f = Path(folder) / "in.srt"
            c = dict(lead=0, end=5000)
            a = "1\n00:00:01,001 --> 00:00:02,001\nOne --> two\nMore"
            b = "00:00:03,001 --> 00:00:04,001\nNext"
            for title in ("2\n", ""):
                for sep in ("\n\n", "\n\n\n", "\n   \n \n"):
                    f.write_bytes((a + sep + title + b).replace("\n", "\r\n").encode("utf-8-sig"))
                    rows = parse_srt(f, c)
                    self.assertEqual([r["in"] for r in rows], [1001, 3001])
                    self.assertEqual(rows[0]["en"], "One --> two\nMore")
                f.write_text(a + "\n" + title + b, encoding="utf8")
                with self.assertRaisesRegex(Problem, "blank line"):
                    parse_srt(f, c)

    def test_picture_edges(self):
        for rate in (25, 24, Fraction(24000, 1001), Fraction(30000, 1001), 50, 60):
            c = dict(fps=[rate.numerator, rate.denominator], lead=17, frames=200)
            for t in range(2500):
                frame = first_picture(t, c)
                self.assertEqual(first_picture(ass_edge(t, c), c), frame)
                self.assertGreaterEqual(17 + int(frame * 1000 / rate + 0.5), t)
                if frame:
                    self.assertLess(17 + int((frame - 1) * 1000 / rate + 0.5), t)

    def test_plain_and_styled(self):
        c = dict(fps=[25, 1], lead=0, frames=75)
        rows = [{"in": 1001, "out": 2001, "kind": "dialogue", "en": "Test"}]
        self.assertIn("0:00:01.01,0:00:02.01", output_ass(rows, [4, 3], c))
        self.assertTrue(aligned_ass(rows, c))
        self.assertFalse(aligned_ass([{"in": 51, "out": 200}], dict(c, fps=[120, 1])))

    def test_high_rate_review_keeps_srt_and_identifies_affected_cue(self):
        clock = dict(fps=[120, 1], frames=240, lead=0, end=2000, aspect=[4, 3])
        rows = [{"in": 51, "out": 1051, "en": "Unchanged", "kind": "dialogue",
                 "speaker": "Actor", "uncertain": False, "id": "cue"}]
        spec = dict(episode=dict(language="English", draft=dict(cues=rows, glossary="")),
                    results=dict(conform=dict(clock=clock)))
        with TemporaryDirectory() as folder, patch.object(language, "result_file"), \
                patch.object(language, "comparison"):
            out = Path(folder)
            result = language.prepare(spec, out, lambda *args: None)
            self.assertFalse(result["assAvailable"])
            self.assertEqual(result["firstUnsupportedASS"], 1)
            self.assertFalse((out / "english.ass").exists())
            self.assertEqual(parse_srt(out / "english.srt", clock)[0]["in"], 51)

    def test_verification_covers_actual_transition(self):
        c = dict(fps=[25, 1], lead=0, frames=150)
        rows = [{"in": 1001, "out": 2001}]
        frames, _, _ = anchors(dict(goal="english", ranges=[], cues=rows),
                               dict(clock=c, warnings=[]))
        self.assertTrue({25, 26, 50, 51}.issubset(frames))

    def test_one_sample_overrun(self):
        for delta, expected in [(-48, -1), (-1, 0), (0, 0), (1, 1), (49, 2)]:
            self.assertEqual(fit_ms(48000, 48000 + delta, 2000), expected)

    def test_exact_mix_duration(self):
        for end, samples in [([4, 1], 192000), ([25, 6], 200000), ([1001, 240], 200200)]:
            self.assertEqual(mix_samples(dict(endTime=end)), samples)
        self.assertEqual(mix_samples(dict(end=4000)), 192000)
