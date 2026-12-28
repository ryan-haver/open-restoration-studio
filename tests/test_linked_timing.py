"""Verify timeline moves using the real revision, dependency and approval rules."""

import shutil
import sqlite3
import subprocess
import unittest
from pathlib import Path

from desk import casting, editorial, language, routing, store, treatments
from desk.core import Conflict, Problem, code, encode


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.st = object.__new__(store.Store)
        self.st.db = sqlite3.connect(":memory:")
        self.st.db.row_factory = sqlite3.Row
        self.addCleanup(self.st.db.close)
        self.st.db.executescript(store.DDL + routing.SCHEMA + editorial.SCHEMA)
        project = self.st.project(dict(name="Show", mode="manual", language="Other"))
        self.ep = e = self.st.episode(project["id"], {"name": "Episode"})
        d = e["draft"]
        d.update(source=code(), cast={"A": {"credit": "One", "scope": "release"}})
        d["cues"] = [
            {"id": code(), "kind": "dialogue", "speaker": "A", "en": str(i),
             "in": i * 1000, "out": i * 1000 + 700}
            for i in (1, 2, 3)
        ]
        self.lines = [row["id"] for row in d["cues"]]
        self.publish("conform", {"clock": {"end": 4000, "lead": 513, "fps": [25, 1]}})
        self.publish("render")
        e["signatures"]["picture"] = {"digest": treatments.identity(e, "picture")}
        self.approve()
        for row in d["cues"]:
            job = code()
            choice = dict(
                job=job, cue=row["id"], basis=casting.line_basis(e, row), file="dry.wav", sha=code(),
                scope="release", source="recorded", performer="One", gain=0, trim=0, tail=0,
                start=row["in"] * 48 + 5, samples=24000, offset=0, offsetExtra=5, fitMs=-199,
            )
            self.publish("take", {"takes": [choice | {"kind": "recorded"}]}, job)
            d["selected"][row["id"]] = choice
        self.publish("mix")
        self.publish("master")
        e["signatures"].update(mix={}, release={"file": "before"})
        with self.st.db:
            self.st.update(e, "fixture", {})

    def publish(self, stage, result=None, job=None):
        self.ep["versions"][stage] = key = job or code()
        self.st.sql(
            "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
            "VALUES(?,?,1,?,'done','','','',?)",
            key, self.ep["id"], stage, encode(result or {}),
        )

    def approve(self):
        e = self.ep
        self.st.invalidate(e, "language")
        self.publish("language")
        e["signatures"]["language"] = {"digest": language.signed_basis(e)}
        e["draft"]["languageOK"] = True
        with self.st.db:
            self.st.update(e, "fixture", {})

    def edit(self, action="moveTiming", **kw):
        self.ep = self.st.change(
            self.ep["id"], self.ep["rev"], action, {"checked": True} | kw
        )
        return self.ep["draft"]

    def undo(self, stack="undo"):
        seq = editorial.summary(self.st, self.ep["id"])[stack]["seq"]
        return self.edit(stack + "Edit", seq=seq)

    def moves(self, shift=0):
        return [
            {"index": i, "in": (i+1)*1000 + shift, "out": (i+1)*1000 + shift + 700}
            for i in (0, 2)
        ]

    def positions(self, d):
        items = d.get("pendingTiming", d)["selected"]
        return [items[uid]["start"] for uid in self.lines]

    def test_held_parent_needs_review_before_retiming(self):
        parent = code()
        uid = self.lines[0]
        d = self.ep["draft"]
        d["selected"][uid]["parents"] = [parent]
        d["takeReviews"] = {uid: {parent: {"pickup": True}}}
        with self.st.db:
            self.st.update(self.ep, "fixture", {})
        with self.assertRaisesRegex(Problem, "source recordings"):
            self.edit(track="linked", moves=self.moves(40))
        self.assertEqual(self.st.get(self.ep["id"])["draft"], d)

    def test_slip_and_undo_keep_language_and_clear_mix(self):
        rev = self.ep["rev"]
        d = self.edit(track="takes", moves=self.moves(), slip=-57)
        self.assertEqual(self.positions(d), [47948, 96005, 143948])
        take = d["selected"][self.lines[0]]
        self.assertEqual((take["offset"], take["offsetExtra"]), (-1, -4))
        self.assertEqual(set(self.ep["signatures"]), {"language", "picture"})
        with self.assertRaises(Conflict):
            self.st.change(self.ep["id"], rev, "moveTiming", {})
        self.assertEqual(self.positions(self.undo()), [48005, 96005, 144005])
        self.assertEqual(self.positions(self.undo("redo")), [47948, 96005, 143948])
        self.assertNotIn("release", self.ep["signatures"])

    def test_linked_review_preserves_basis_and_requires_new_approval(self):
        old = self.ep["draft"]["selected"][self.lines[0]]["basis"]
        d = self.edit(track="linked", moves=self.moves(40), slip=-5)
        self.assertFalse(d["selected"])
        self.assertEqual(self.positions(d), [49920, 96005, 145920])
        with self.assertRaises(Problem):
            self.edit("resolveTiming")
        self.approve()
        d = self.edit("resolveTiming")
        self.assertNotIn("pendingTiming", d)
        take = d["selected"][self.lines[0]]
        self.assertEqual(take["recordingBasis"], old)
        self.assertNotEqual(take["basis"], old)
        self.assertEqual(self.positions(d), [49920, 96005, 145920])
        casting.spec_inputs(self.st, self.ep, "mix")
        self.assertNotIn("mix", self.ep["versions"])
        self.st.sql("UPDATE jobs SET result=? WHERE id=?", encode({"takes":[]}), take["job"])
        with self.assertRaises(Problem):
            casting.spec_inputs(self.st, self.ep, "mix")

    def test_lock_dialogue_undo_and_discard(self):
        d = self.edit(track="captions", moves=self.moves(40))
        self.assertEqual(self.positions(d), [48005, 96005, 144005])
        held = d["pendingTiming"]["selected"][self.lines[0]]
        self.assertEqual(held["offset"] * 48 + held["offsetExtra"], -40 * 48 + 5)
        d = self.undo()
        self.assertEqual(self.positions(d), [48005, 96005, 144005])
        self.assertEqual(d["cues"][0]["in"], 1000)
        self.assertFalse(d["selected"])
        self.assertEqual(set(self.ep["signatures"]), {"picture"})
        self.assertNotIn("pendingTiming", self.edit("resolveTiming", discard=True))

    def test_conflicts_require_new_review(self):
        self.edit(track="linked", moves=self.moves(40))
        self.approve()
        self.ep["draft"]["cast"]["A"]["scope"] = "review"
        with self.st.db:
            self.st.update(self.ep, "fixture", {})
        with self.assertRaises(Problem):
            self.edit("resolveTiming")

    def test_reject_lock_conflict_overlap_boundary_and_duplicate(self):
        for params in (
            {"track": "takes", "moves": self.moves(10)},
            {"track": "captions", "moves": self.moves(10), "slip": 20},
            {"track": "linked", "moves": self.moves(-400)},
            {"track": "linked", "moves": self.moves(10) * 2},
            {"track": "linked", "moves": self.moves(), "slip": -48006},
            {"track": "linked", "moves": self.moves(), "checked": False},
        ):
            with self.subTest(params=params), self.assertRaises(Problem):
                self.edit(**params)
        self.assertEqual(self.ep["rev"], self.st.get(self.ep["id"])["rev"])

    @unittest.skipUnless(shutil.which("node"), "Timeline controls require Node")
    def test_preview(self):
        subprocess.run(["node", str(Path(__file__).with_name("timing-preview.mjs"))], check=True)
