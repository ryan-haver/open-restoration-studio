"""Carry catalog context into a fresh SRT while protecting editorial decisions."""

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desk import casting, continuity, dialogue, language, store
from desk.core import digest, Problem


class Fixture:
    def __init__(self, home):
        self.root = home
        (home / "assets").mkdir()
        self.source = home / "assets" / "draft.srt"
        self.source.write_text(
            "1\n00:00:00,200 --> 00:00:01,000\nA line.\n\n2\n00:00:01,080 --> 00:00:02,190\nAn echo.\n",
            encoding="utf-8",
        )
        self.asset = dict(
            id="a" * 32,
            role="english",
            episode="e" * 32,
            file="draft.srt",
            sha=digest(self.source),
        )
        self.decisions = []

    def data(self, table, key):
        assert table == "assets" and key == self.asset["id"]
        return self.asset

    def update(self, ep, event, receipt):
        self.decisions.append((event, receipt))
        ep["rev"] += 1

    def invalidate(self, ep, stage):
        dialogue.invalidate(ep, stage)


class TestContext(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        st = self.st = Fixture(Path(sandbox.name).resolve())
        c = dict(lead=200, end=3200, frames=75, aspect=[4, 3], fps=[25, 1])
        self.results = {"conform": {"clock": c}}
        self.ep = dict(
            id="e" * 32,
            rev=5,
            signatures={},
            versions={"conform": "f" * 32},
            draft=store.fresh("manual"),
        )
        dialogue.actions(
            st,
            self.ep,
            self.results,
            {"asset": st.asset["id"], "replace": True},
            "openSrt",
        )
        self.item = dict(
            library="local",
            key="A1",
            title="Example",
            start=18,
            stop=93,
            pts=200,
            duration=3200,
            aspect=[4, 3],
            fps=[25, 1],
            rows=[
                dict(
                    id="one",
                    en="A line.",
                    zh="一句。",
                    who="Visitor",
                    role="V",
                    style="HighThought",
                    chapter="Act 1",
                    out=1000,
                    **{"in": 200},
                ),
                dict(
                    id="two",
                    en="An echo.",
                    zh="回音。",
                    who="Vocal",
                    role="End",
                    style="Credits",
                    chapter="",
                    out=2190,
                    **{"in": 1080},
                ),
            ],
        )
        self.rows, self.receipt = continuity.preview(
            st, self.ep, self.results, self.item
        )

    def commit(self, **changes):
        payload = dict(item=self.item, checked=True, ticket=self.receipt["ticket"])
        dialogue.actions(
            self.st, self.ep, self.results, payload | changes, "reviewNotes"
        )

    def test_copy(self):
        d = self.ep["draft"]
        before = deepcopy(d["cues"])
        self.assertTrue(all(not x["speaker"] for x in before))
        self.assertEqual(len(self.st.decisions), 1)
        self.ep["versions"].update(translation="t", language="l", master="m")
        self.ep["signatures"].update(mix={}, release={})
        self.commit()
        self.assertEqual(self.ep["versions"], {"conform": "f" * 32})
        self.assertEqual(self.ep["signatures"], {})
        self.assertFalse(d["selected"] or d["languageOK"] or d["dub"])
        for a, b in zip(before, d["cues"], strict=True):
            for k in ("id", "en", "in", "out", "uncertain", "dub", "meaning"):
                self.assertEqual(a[k], b[k])
        self.assertEqual([r["speaker"] for r in casting.spoken(d)], ["Visitor"])
        self.assertEqual(self.rows[0]["source"], "一句。")
        self.assertIn("Inner thought", self.rows[0]["direction"])
        self.assertEqual(d["originDraft"], "review-" + self.receipt["ticket"])
        self.assertEqual(d["imported"], self.st.asset["id"])
        self.assertEqual(digest(self.st.source), self.st.asset["sha"])
        self.assertEqual(self.st.decisions[-1], ("review speaker notes", self.receipt))
        with self.assertRaises(Problem):
            self.commit()

    def test_reject_changed_inputs(self):
        original = deepcopy(self.ep)
        for field, value in [
            ("fps", [24, 1]),
            ("duration", 3201),
            ("pts", 0),
            ("start", 17),
            ("stop", True),
            ("aspect", [16, 9]),
            ("rows", self.item["rows"][:1]),
            ("unwanted", "more"),
            ("key", "Other cut"),
        ]:
            with self.subTest(field=field), self.assertRaises(Problem):
                self.commit(item=self.item | {field: value})
        for field, value in [
            ("in", 201),
            ("out", 999),
            ("en", "A line!"),
            ("id", "two"),
            ("zh", "changed"),
            ("zh", " "),
            ("chapter", ["unexpected"]),
            ("who", "Other"),
            ("style", "mystery"),
            ("authorization", True),
            ("out", 1000.0),
            ("role", None),
        ]:
            changed = deepcopy(self.item)
            changed["rows"][0][field] = value
            with self.subTest(field=field), self.assertRaises(Problem):
                self.commit(item=changed)
        for change in ({"ticket": None}, {"checked": False}, {"checked": "yes"}):
            with self.assertRaises(Problem):
                self.commit(**change)
        self.assertEqual(self.ep, original)
        self.assertEqual(len(self.st.decisions), 1)

    def test_import_changes(self):
        d = self.ep["draft"]
        asset = self.st.asset["id"]
        payload = {"cues": deepcopy(d["cues"])}
        store.amend(d, "cues", payload, self.results)
        self.assertEqual(d["originDraft"], asset)
        payload["cues"][0]["speaker"] = "Edited"
        store.amend(d, "cues", payload, self.results)
        self.assertEqual(d["originDraft"], "edited-" + asset)
        self.assertEqual(d["imported"], asset)
        with self.assertRaises(Problem):
            continuity.preview(self.st, self.ep, self.results, self.item)
        dialogue.actions(
            self.st, self.ep, self.results, {"asset": asset, "replace": True}, "openSrt"
        )
        self.assertEqual(d["originDraft"], asset)
        continuity.preview(self.st, self.ep, self.results, self.item)

    def test_stale_or_edited(self):
        base = deepcopy(self.ep)
        for key, value in (
            ("speaker", "Editor"),
            ("en", "Changed"),
            ("source", "A note"),
            ("uncertain", True),
        ):
            self.ep = deepcopy(base)
            self.ep["draft"]["cues"][1][key] = value
            with self.subTest(edit=key), self.assertRaises(Problem):
                continuity.preview(self.st, self.ep, self.results, self.item)
        self.ep = deepcopy(base)
        self.ep["rev"] += 1
        with self.assertRaises(Problem):
            self.commit()
        self.ep = deepcopy(base)
        self.ep["signatures"]["language"] = {"name": "reviewer"}
        with self.assertRaises(Problem):
            continuity.preview(self.st, self.ep, self.results, self.item)
        self.ep = deepcopy(base)
        self.st.asset["episode"] = "c" * 32
        with self.assertRaises(Problem):
            self.commit()
        self.st.asset["episode"] = base["id"]
        self.st.source.write_text("modified", encoding="utf8")
        with self.assertRaises(Problem):
            self.commit()
        self.assertEqual(self.ep, base)

    def test_roles(self):
        for style, expected in (
            ("HighNarration", "narration"),
            ("Dialogue", "dialogue"),
            ("Lyrics", "song"),
            ("Credit", "sign"),
            ("Title", "sign"),
            ("Sign", "sign"),
        ):
            with self.subTest(style=style):
                item = deepcopy(self.item)
                item["rows"][0]["style"] = style
                rows, _ = continuity.preview(self.st, self.ep, self.results, item)
                self.assertEqual(rows[0]["kind"], expected)
                self.assertEqual(
                    set(rows[0]),
                    set(
                        language.parse_srt(
                            self.st.source, self.results["conform"]["clock"]
                        )[0]
                    ),
                )
