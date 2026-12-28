"""Test separate sidecars without attaching them to the approved English master."""

import unittest
import tempfile
from pathlib import Path

from desk import captions, editorial
from desk.core import Conflict, Problem
from desk.store import Store
from test_reconform import prepare


class Sidecars(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.st = Store(Path(tmp.name))
        self.addCleanup(self.st.close)
        project = self.st.project(
            dict(name="Pilot", language="Cantonese", mode="manual")
        )["id"]
        self.ep = prepare(self.st, project, "A")
        self.line = dict(
            start=80, end=1200, kind="speech", position="bottom", line="One & two"
        )
        self.sound = dict(
            start=300, end=1400, kind="sound", position="top", line="[Bird calls]"
        )
        self.base = dict(name="Dialogue", tag="en-GB", events=[self.sound, self.line])

    def change(self, command="saveCaptions", **p):
        self.ep = self.st.change(
            self.ep["id"], self.ep["rev"], command, {"checked": True, **p}
        )

    def approve(self, key):
        self.change(
            "approveCaptions",
            track=key,
            reviewer="Editor",
            basis=captions.identity(self.ep, key),
        )

    def test_review_cycle(self):
        self.change(**self.base)
        (key,) = self.ep["draft"]["captions"]
        before = self.ep["rev"]
        with self.assertRaises(Problem):
            captions.export(self.ep, key, False)
        self.approve(key)
        export = captions.export(self.ep, key, False)
        self.assertTrue(export["approved"])
        self.assertFalse(export["warnings"])
        self.assertIn(
            "00:00:00.080 --> 00:00:01.200 line:85%\nOne &amp; two", export["content"]
        )
        self.assertIn("line:10%\n[Bird calls]", export["content"])
        self.assertNotIn("Editor", export["content"])
        with self.assertRaises(Conflict):
            self.st.change(
                self.ep["id"], before, "withdrawCaptions", dict(track=key, checked=True)
            )
        self.change(**(self.base | dict(tag="fr")))
        (other,) = set(self.ep["draft"]["captions"]) - {key}
        self.approve(other)
        with self.assertRaises(Problem):
            self.change("removeCaptions", track=key)
        self.change("withdrawCaptions", track=key)
        self.assertTrue(captions.approved(self.ep, other))
        self.assertFalse(captions.approved(self.ep, key))
        self.change("removeCaptions", track=key)
        seq = editorial.summary(self.st, self.ep["id"])["undo"]["seq"]
        self.change("undoEdit", seq=seq)
        self.assertFalse(captions.approved(self.ep, key))
        self.assertTrue(captions.approved(self.ep, other))
        self.assertEqual(self.ep["draft"]["cues"], [])

    def test_collision_and_invalidation(self):
        self.change(
            **(
                self.base
                | dict(events=[self.line, self.sound | dict(position="bottom")])
            )
        )
        (key,) = self.ep["draft"]["captions"]
        self.assertTrue(captions.export(self.ep, key, True)["warnings"])
        with self.assertRaises(Problem):
            self.approve(key)
        self.change(**self.base, track=key)
        self.approve(key)
        self.change(**(self.base | dict(events=[self.sound])), track=key)
        self.assertFalse(captions.approved(self.ep, key))
        seq = editorial.summary(self.st, self.ep["id"])["undo"]["seq"]
        self.change("undoEdit", seq=seq)
        self.assertFalse(captions.approved(self.ep, key))
        self.st.invalidate(self.ep, "conform")
        self.assertNotIn("captions", self.ep["draft"])

    def test_team_review_separation(self):
        import studio_access
        from aiohttp.web import HTTPForbidden

        token = studio_access.CURRENT.set(dict(id="Writer",role="editor"))
        try:
            self.change(**self.base)
            key, = self.ep["draft"]["captions"]
            for role in ("editor", "admin", "approver"):
                studio_access.CURRENT.set(dict(id="Writer",role=role))
                with self.assertRaises(HTTPForbidden):
                    studio_access.action(self.st,self.ep["id"],"approveCaptions",{})
            studio_access.CURRENT.set(dict(id="Independent",role="approver"))
            studio_access.action(self.st,self.ep["id"],"approveCaptions",{})
            self.approve(key)
            self.assertEqual(self.ep["signatures"]["captions"][key]["reviewer"],"Independent")
            self.assertNotIn("release",self.ep["signatures"])
            studio_access.action(self.st,self.ep["id"],"withdrawCaptions",{})
            self.change("withdrawCaptions",track=key)
        finally:
            studio_access.CURRENT.reset(token)

    def test_bad_rows(self):
        for bad in (
            dict(start=0),
            dict(end=8500),
            dict(line=""),
            dict(kind="music"),
            dict(position="unknown"),
            dict(line="1 --> 2"),
        ):
            with self.assertRaises(Problem):
                self.change(**(self.base | dict(events=[self.line | bad])))
        with self.assertRaises(Problem):
            self.change(**(self.base | dict(tag="not a tag")))
