"""Per-character processing, sample placement and approval regression checks."""

import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from desk import dialogue, sound
from desk.core import Problem


class CharacterInserts(TestCase):
    def test_controls_are_opt_in_and_bound_to_the_cast(self):
        self.assertEqual(sound.voice_filters({}), "")
        self.assertEqual(dialogue.voice_effects({"A": {"threshold": 0}}, {"A"}), {})
        for value in (
            [],
            {"B": {}},
            {"A": 1},
            {"A": {"chain": "unsupported"}},
            {"A": {"threshold": -37}},
            {"A": {"threshold": 1}},
            {"A": {"presence": -7}},
            {"A": {"deess": 101}},
            {"A": {"presence": True}},
            {"A": {"deess": 1.5}},
        ):
            with self.subTest(value=value), self.assertRaises(Problem):
                dialogue.voice_effects(value, {"A"})

    def test_save_invalidates_delivery_but_preserves_dry_recordings(self):
        ep = dict(
            draft=dict(cast={"A": {}}, selected={"1": {"cue": "1"}}, dub=True),
            versions=dict(conform="c", take="t", mix="m", master="file"),
            signatures=dict(mix={}, release={}, language={}),
        )
        store = Mock()
        store.invalidate.side_effect = dialogue.invalidate
        request = {"bus": {"effects": {"A": {"presence": 3}}}}
        dialogue.actions(store, ep, {"conform": {}}, request, "levels")
        self.assertEqual(ep["versions"], {"conform": "c", "take": "t"})
        self.assertEqual(ep["signatures"], {"language": {}})
        self.assertEqual(ep["draft"]["selected"]["1"]["cue"], "1")
        self.assertFalse(ep["draft"]["dub"])
        self.assertEqual(ep["draft"]["bus"]["effects"]["A"]["presence"], 3)
        dialogue.invalidate(ep, "conform")
        self.assertNotIn("bus", ep["draft"])

    def test_each_filter_changes_the_signal_without_retiming(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "dry.wav"
            rate = sound.RATE
            count = rate * 4 + 777
            for settings, frequency, low, high in (
                ({"presence": 6}, 3500, 1.9, 2.1),
                ({"threshold": -24}, 300, 0.2, 0.8),
                ({"deess": 65}, 8200, 0, 0.9),
            ):
                with self.subTest(settings=settings):
                    tone = 0.35 * np.sin(np.arange(count) * (2 * np.pi * frequency / rate))
                    raw = np.pad(tone, (128, 512))
                    with wave.open(str(source), "wb") as wav:
                        wav.setparams((1, 3, rate, 0, "NONE", "NONE"))
                        sound.write24(wav, raw)
                    before = source.read_bytes()
                    samples = sound.render_voice(source, 80, count + 48, sound.voice_filters(settings))
                    self.assertEqual(source.read_bytes(), before)
                    self.assertEqual(samples.shape, (count + 48, 1))
                    self.assertEqual(np.flatnonzero(samples)[0], 49)
                    for tail in (samples[rate:rate + 500], samples[rate * 4:]):
                        ratio = np.sqrt(np.mean(tail ** 2)) / np.sqrt(np.mean(tone ** 2))
                        self.assertGreater(ratio, low)
                        self.assertLess(ratio, high)

    def test_refuse_short_invalid_or_nonfinite_audio(self):
        for result in (b"short", np.array([np.nan], dtype="<f4").tobytes()):
            with patch.object(sound, "ff", return_value=result), self.assertRaises(Problem):
                sound.render_voice("dry.wav", 0, 1, "deesser=i=0.5")
