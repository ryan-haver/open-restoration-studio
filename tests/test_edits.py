import tempfile
import unittest
from pathlib import Path

from desk.core import Problem, Conflict
from desk.store import Store


class Edits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.st = Store(self.root)
        self.addCleanup(lambda: self.st.close())
        self.project = self.st.project(dict(name="Film", language="English", mode="manual"))["id"]
        self.key = self.st.episode(self.project, dict(name="Pilot"))["id"]

    def edit(self, action, **p):
        return self.st.change(self.key, self.st.get(self.key)["rev"], action, p)

    def history(self):
        return self.st.view(self.key)["editHistory"]

    def test_reopen_and_branch(self):
        self.edit("delivery", goal="picture")
        self.edit("savePoint", label="control")
        self.edit("delivery", goal="english")
        self.st.close()
        self.st = Store(self.root)
        h = self.history()
        undo = h["undo"]["seq"]
        ep = self.edit("undoEdit", seq=undo, checked=True)
        self.assertEqual(ep["draft"]["goal"], "picture")
        with self.assertRaises(Conflict):
            self.st.change(self.key, ep["rev"] - 1, "redoEdit", {})
        with self.assertRaises(Problem):
            self.edit("undoEdit", seq=undo, checked=True)
        redo = self.history()["redo"]["seq"]
        self.assertEqual(self.edit("redoEdit", seq=redo, checked=True)["draft"]["goal"], "english")
        self.edit("undoEdit", seq=self.history()["undo"]["seq"], checked=True)
        self.edit("delivery", goal="dub")
        self.assertIsNone(self.history()["redo"])
        seq = h["points"][0]["seq"]
        other = self.st.episode(self.project, dict(name="other"))
        with self.assertRaises(Problem):
            self.st.change(other["id"], 1, "restorePoint", dict(seq=seq, checked=True))
        self.assertEqual(self.edit("restorePoint", seq=seq, checked=True)["draft"]["goal"], "picture")
        self.edit("deletePoint", seq=seq, checked=True)
        self.assertFalse(self.history()["points"])

    def test_revocation_and_bounded_history(self):
        ep = self.st.get(self.key)
        with self.st.db:
            ep["draft"]["cast"] = {"A": {"at": "then"}}
            ep["draft"]["selected"] = {"cue": {"take": "old"}}
            ep["signatures"]["language"] = {"at": "then"}
            self.st.update(ep, "initial", {})
        self.edit("savePoint", label="old")
        with self.st.db:
            ep["draft"].update(cast={}, selected={})
            ep["signatures"] = {}
            self.st.update(ep, "withdraw", {})
        ep = self.edit("restorePoint", seq=self.history()["points"][0]["seq"], checked=True)
        self.assertFalse(ep["signatures"] or ep["draft"]["cast"] or ep["draft"]["selected"])
        for i in range(36):
            self.edit("delivery", goal=["picture", "english"][i % 2])
        self.assertEqual(self.st.sql("SELECT count(*) FROM edit_states WHERE stack='undo'").fetchone()[0], 30)
        self.st.sql("INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs) "
                    "VALUES('test',?,1,'sample','queued','','','')", self.key)
        with self.assertRaises(Problem):
            self.edit("undoEdit", seq=self.history()["undo"]["seq"], checked=True)
