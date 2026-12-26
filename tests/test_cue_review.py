"""Compare the editor's review filters with the real server checks and sign-off rules."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

from desk.core import Problem
from desk.language import checks, timing


def case(fps):
    clock = dict(fps=fps, lead=200)
    rows, required = [], []
    num, den = fps
    frame = (1000 * den + num - 1) // num
    gap = (2000 * den + num - 1) // num

    def add(duration=1000, space=gap, **values):
        start = (rows[-1]["out"] if rows else clock["lead"]) + space
        row = {
            "id": str(len(rows)),
            "in": start,
            "out": start + duration,
            "speaker": "Guide",
            "source": "台詞",
            "kind": "dialogue",
            "en": "Yes.",
            "uncertain": False,
            **values,
        }
        rows.append(row)
        try:
            timing(row, clock)
        except Problem:
            required.append(True)
        else:
            required.append(False)

    for duration in (frame - 1, frame, 832, 833, 7000, 7001):
        add(duration)
    for space in (0, gap - 1, gap, gap + 1):
        add(space=space)
    for count in (0, 17, 18, 20, 21, 42, 43):
        add(en="🐉" * count)
    add(5000, en="x" * 42 + "\n" + "y" * 42)
    add(en="a\nb\nc")
    add(uncertain=True)
    for kind in ("sign", "narration", "dialogue", "song"):
        add(kind=kind, speaker="")
    clock["end"] = rows[-1]["out"]
    return dict(clock=clock, rows=rows, checks=checks(rows, clock), required=required)


class CueReview(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise the editor")
    def test_review_filters_and_timing(self):
        rates = [(24, 1), (25, 1), (30, 1), (50, 1), (24000, 1001), (30000, 1001)]
        subprocess.run(
            ["node", str(Path(__file__).with_name("cue-review.mjs"))],
            input=json.dumps([case(rate) for rate in rates]).encode(),
            check=True,
        )
