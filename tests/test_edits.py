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
        self.project = self.st.project(
            dict(name="Film", language="English", mode="manual")
        )["id"]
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
        self.assertEqual(
            self.edit("redoEdit", seq=redo, checked=True)["draft"]["goal"], "english"
        )
        self.edit("undoEdit", seq=self.history()["undo"]["seq"], checked=True)
        self.edit("delivery", goal="dub")
        self.assertIsNone(self.history()["redo"])
        seq = h["points"][0]["seq"]
        other = self.st.episode(self.project, dict(name="other"))
        with self.assertRaises(Problem):
            self.st.change(other["id"], 1, "restorePoint", dict(seq=seq, checked=True))
        self.assertEqual(
            self.edit("restorePoint", seq=seq, checked=True)["draft"]["goal"], "picture"
        )
        self.edit("deletePoint", seq=seq, checked=True)
        self.assertFalse(self.history()["points"])

    def test_template_and_report(self):
        from desk import notes
        from desk.core import code

        self.edit("saveTerm", bookRev=0, source="name", english="Name")
        data = dict(
            name="Second",
            requestId=code(),
            template=self.project,
            bible=True,
            titles=True,
        )
        project = self.st.setup_project(data)["id"]
        self.assertEqual(project, self.st.setup_project(data)["id"])
        self.assertEqual(len(notes.book(self.st, "series." + project)["entries"]), 1)
        report = notes.report(self.st, project)
        self.assertEqual(len(report["episodes"]), 1)
        self.assertEqual(report["episodes"][0]["name"], "Pilot")
        self.assertFalse(
            report["assetBytes"] or report["jobs"] or report["total"]["holds"]
        )
        self.assertNotEqual(report["episodes"][0]["episode"], self.key)

    def test_terminology_and_memory(self):
        from desk import notes, language

        self.edit("saveTerm", bookRev=0, source="甲", english="A", aliases="Ah")
        with self.assertRaises(Conflict):
            self.edit("saveTerm", bookRev=0, source="乙", english="B")
        other = self.st.episode(self.project, dict(name="Two"))
        self.assertEqual(
            self.st.view(other["id"])["bible"]["entries"][0]["aliases"], "Ah"
        )
        ep = self.st.get(self.key)
        ep["draft"]["cues"] = [
            {"id": "x", "in": 100, "source": "甲", "en": "A", "speaker": "B"},
            {
                "id": "y",
                "in": 200,
                "source": "When do we meet?",
                "en": "When?",
                "speaker": "C",
            },
        ]
        ep["versions"]["language"] = "fixture"
        ep["signatures"]["language"] = {"digest": language.signed_basis(ep)}
        with self.st.db:
            self.st.update(ep, "fixture", {})
        self.assertEqual(notes.memory(self.st, other, "甲")[0]["english"], "A")
        self.assertEqual(notes.memory(self.st, other, "When do we meet!"), [])
        related = notes.memory(self.st, other, "When do we meet!", True)
        self.assertEqual(related[0]["cue"], "y")
        self.assertLess(related[0]["similarity"], 100)
        ep["signatures"] = {}
        with self.st.db:
            self.st.update(ep, "withdraw", {})
        self.assertFalse(notes.memory(self.st, other, "甲"))
        self.assertFalse(notes.memory(self.st, other, "When do we meet!", True))

    def test_recover_matching_shot_only(self):
        from desk import editorial
        from desk.core import code, encode

        with self.st.db:
            ep = self.st.get(self.key)
            jid = code()
            ep["versions"]["conform"] = jid
            self.st.sql(
                "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
                "VALUES(?,?,1,'conform','done','','','',?)",
                jid,
                self.key,
                encode({"clock": {"frames": 50}, "localSize": [320, 180]}),
            )
            self.st.update(ep, "fixture", {})
        original = [
            dict(first=0, end=20, use="clean"),
            dict(first=20, end=50, use="soft"),
        ]
        self.edit("shots", ranges=original)
        self.edit("savePoint", label="Original")
        point = editorial.summary(self.st, self.key)["points"][0]["seq"]
        self.edit("shots", ranges=[dict(x, use="scale") for x in original])
        ep = self.edit("restoreItem", seq=point, index=0, kind="shot", checked=True)
        self.assertEqual([r["use"] for r in ep["draft"]["ranges"]], ["clean", "scale"])
        self.edit("shots", ranges=[dict(first=0, end=50, use="scale")])
        with self.assertRaises(Problem):
            self.edit("restoreItem", seq=point, index=0, kind="shot", checked=True)

    def test_selection_is_one_edit_and_validates_the_final_timeline(self):
        from desk import editorial
        from desk.core import code, encode
        from desk.store import validate_cues

        ep = self.st.get(self.key)
        with self.st.db:
            jid = code()
            ep["versions"]["conform"] = jid
            self.st.sql(
                "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
                "VALUES(?,?,1,'conform','done','','','',?)", jid, self.key,
                encode({"clock":{"frames":50,"end":2000,"lead":0,"fps":[25,1]},"localSize":[320,180]}),
            )
            self.st.update(ep,"fixture",{})
        cues = validate_cues([{"in":0,"out":1000,"en":"One"},{"in":1000,"out":1900,"en":"Two"}],2000)
        self.edit("cues",cues=cues)
        self.edit("shots",ranges=[dict(first=0,end=50,use="clean")])
        self.edit("savePoint",label="Start")
        point = editorial.summary(self.st,self.key)["points"][0]["seq"]
        self.edit("shots",ranges=[dict(first=0,end=50,use="scale")])
        revised = [dict(cues[0],out=800),cues[1]|{"in":800}]
        before = self.edit("cues",cues=revised)
        a,b,shot = dict(kind="cue",index=0),dict(kind="cue",index=1),dict(kind="shot",index=0)
        for invalid in [[shot,a],[a,a],[a,b,dict(kind="take",index=0)],[],[None]]:
            with self.assertRaises(Problem):
                self.edit("restoreItem",seq=point,items=invalid,checked=True)
            self.assertEqual(self.st.get(self.key),before)
        applied = self.edit("restoreItem",seq=point,items=[a,b,shot],checked=True)
        self.assertEqual(applied["rev"],before["rev"]+1)
        self.assertEqual(applied["draft"]["cues"],cues)
        self.assertEqual(applied["draft"]["ranges"][0]["use"],"clean")
        undo = editorial.summary(self.st,self.key)["undo"]["seq"]
        reverted = self.edit("undoEdit",seq=undo,checked=True)
        self.assertEqual(reverted["draft"]["cues"],revised)
        self.assertEqual(reverted["draft"]["ranges"][0]["use"],"scale")

    def test_project_backup_and_verified_relink(self):
        from desk import backup, intake, notes
        from desk.core import code
        from zipfile import ZipFile

        private = self.st.project(
            dict(name="UnrelatedCase", language="Other", mode="manual")
        )
        other = self.st.episode(private["id"], dict(name="Private"))
        self.st.change(
            other["id"],
            other["rev"],
            "saveTerm",
            dict(bookRev=0, source="Private term", english="X"),
        )
        inbox = self.root / "inbox"
        original = inbox / "old.mp4"
        original.write_bytes(b"original")
        asset = intake.pick(inbox, intake.descr(original)["id"], self.key)
        self.st.asset(self.key, self.st.get(self.key)["rev"], asset)
        self.edit("saveTerm", bookRev=0, source="Visible", english="Y")
        self.edit("savePoint", label="Checkpoint")
        unrelated = self.root / "reviews" / code()
        unrelated.mkdir()
        (unrelated / "reviews.sqlite3").write_bytes(b"unrelated review")
        bundle = self.root / "single.zip"
        original.rename(inbox / "renamed.mp4")
        options = dict(project=self.project, relink=True)
        with self.assertRaises(Problem):
            backup.create(self.root, inbox, bundle, project=self.project)
        (inbox / "copy.mp4").write_bytes(b"original")
        with self.assertRaisesRegex(Problem, "unique"):
            backup.create(self.root, inbox, bundle, **options)
        (inbox / "copy.mp4").write_bytes(b"different")
        proof = backup.create(self.root, inbox, bundle, **options)
        self.assertEqual(proof["project"], self.project)
        with ZipFile(bundle) as z:
            self.assertNotIn(b"UnrelatedCase", z.read("production.sqlite3"))
            self.assertFalse(any(x.startswith("reviews/") for x in z.namelist()))
        target = self.root / "isolated"
        self.assertEqual(backup.restore(bundle, target, proof["sha256"])["episodes"], 1)
        self.assertEqual((target / "inbox" / "old.mp4").read_bytes(), b"original")
        self.assertFalse(original.exists())
        restored = Store(target)
        self.addCleanup(restored.close)
        self.assertTrue(restored.paused())
        self.assertEqual(
            restored.view(self.key)["editHistory"]["points"][0]["label"], "Checkpoint"
        )
        self.assertEqual(
            notes.book(restored, "series." + self.project)["entries"][0]["source"],
            "Visible",
        )
        self.assertFalse(notes.book(restored, "series." + private["id"])["entries"])
        with self.assertRaises(Problem):
            restored.data("projects", private["id"])

    def test_archive_hold_and_full_backup_visibility(self):
        from desk import backup
        from desk.core import code, record, now
        from desk.maintenance import Maintenance
        import os

        with self.st.db:
            self.st.sql("INSERT INTO settings VALUES ('shutdown','unresolved')")
        with self.assertRaisesRegex(Problem, "shutdown hold"):
            backup.create(
                self.root,
                self.root / "inbox",
                self.root / "project.zip",
                project=self.project,
            )
        m = Maintenance(self.st, self.root / "inbox")
        for i in range(14):
            key = code()
            (m.target / (key + ".zip")).write_bytes(b"test")
            path = m.target / (key + ".json")
            record(
                path,
                dict(
                    size=4,
                    sha256=key,
                    entries=2,
                    created=now(),
                    project=self.project if i else None,
                ),
            )
            os.utime(path, (100 + i, 100 + i))
        recent = m.summary()["recent"]
        self.assertEqual(len(recent), 13)
        self.assertIsNone(recent[-1]["project"])
        self.assertTrue(all(x["project"] for x in recent[:-1]))

    def test_public_labels_are_separate_from_main_dialogue(self):
        from desk.language import cue, srt, output_ass

        base = cue(dict(en="Ready?"), 0, 2000, "id")
        self.assertNotIn("sdh", base)
        self.assertNotIn("position", base)
        row = cue(dict(base, sdh="[Bell]", position="top"), 0, 2000, "id")
        self.assertEqual(row["sdh"], "[Bell]")
        self.assertEqual(row["position"], "top")
        self.assertNotIn("Bell", srt([row]))
        self.assertNotIn("Bell", output_ass([row], [4, 3]))
        for bad in ({"sdh": "{tag}"}, {"position": "unknown"}):
            with self.assertRaises(Problem):
                cue(base | bad, 0, 2000, "id")

    def test_treatment_finding_bounds(self):
        from desk import notes
        from desk.core import code, encode

        with self.st.db:
            ep = self.st.get(self.key)
            for kind, result in (
                ("conform", {"clock": {"frames": 200}, "localSize": [80, 60]}),
                ("sample", {"range": [30, 90]}),
            ):
                jid = code()
                ep["versions"][kind] = jid
                self.st.sql(
                    "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
                    "VALUES(?,?,1,?,'done','','','',?)",
                    jid,
                    self.key,
                    kind,
                    encode(result),
                )
            self.st.update(ep, "fixture", {})
        area = dict(x=3, y=4, w=6, h=8)
        args = dict(
            reference=ep["versions"]["conform"],
            area=area,
            inspected=ep["versions"]["sample"],
            note="Review",
            track="picture",
            severity="review",
        )
        for frame in (29, 90):
            with self.assertRaisesRegex(Problem, "inside the inspected"):
                self.edit("fileIssue", frame=frame, bookRev=0, **args)
        for rev, frame in enumerate((30, 89)):
            self.edit("fileIssue", frame=frame, bookRev=rev, **args)
        entries = notes.book(self.st, "qc." + self.key)["entries"]
        self.assertEqual(
            [(r["frame"], r["area"], r["inspected"]) for r in entries],
            [(frame, area, args["inspected"]) for frame in (30, 89)],
        )

    def test_project_forecast(self):
        from desk import notes
        from desk.core import code, encode

        def insert(episode, status):
            self.st.sql(
                "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result,started,ended) "
                "VALUES(?,?,1,'render',?,'','','',?,'2026-01-01T00:00:00','2026-01-01T00:00:12')",
                code(),
                episode,
                status,
                encode({"files": {"output": {"size": 120}}}),
            )

        with self.st.db:
            insert(self.key, "queued")
            insert(self.key, "failed")
            for _ in range(2):
                insert(self.key, "done")
            self.assertNotIn("seconds", notes.forecast(self.st, self.project)[0])
            insert(self.key, "done")
            second = self.st.episode(self.project, dict(name="Two"))
            insert(second["id"], "queued")
            self.assertEqual(
                notes.report(self.st, self.project)["queueForecast"],
                [dict(kind="render", samples=3, queued=2, seconds=24, outputBytes=240)],
            )

    def test_hold_survives_restore(self):
        from desk import notes
        from desk.core import code, encode

        self.edit("savePoint", label="before")
        point = self.history()["points"][0]["seq"]
        with self.st.db:
            ep = self.st.get(self.key)
            jid = code()
            ep["versions"]["conform"] = jid
            self.st.sql(
                "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
                "VALUES(?,?,1,'conform','done','','','',?)",
                jid,
                self.key,
                encode({"clock": {"frames": 50}}),
            )
            self.st.update(ep, "fixture", {})
        before = self.st.get(self.key)["rev"]
        self.edit(
            "fileIssue",
            frame=12,
            severity="block",
            track="voice",
            bookRev=0,
            owner="alex",
            note="Clipped @lee. Please check with @kim.smith.",
        )
        self.assertEqual(before, self.st.get(self.key)["rev"])
        issues = notes.book(self.st, "qc." + self.key)
        key = issues["entries"][0]["id"]
        from studio_access import CURRENT
        for user, expected in (("alex", "Assigned"), ("lee", "Mentioned"), ("le", None),
                               ("kim", None), ("kim.smith", "Mentioned")):
            token = CURRENT.set({"role": "editor", "id": user})
            try:
                tasks = notes.review_tasks(self.st)
                self.assertEqual(tasks["total"], int(expected is not None))
                if expected:
                    self.assertEqual(tasks["items"][0]["reason"], expected)
                    self.assertNotIn("note", tasks["items"][0])
            finally:
                CURRENT.reset(token)
        self.edit("restorePoint", seq=point, checked=True)
        with self.assertRaisesRegex(Problem, "blocking QC"):
            self.edit("approve")
        with self.assertRaisesRegex(Problem, "recheck"):
            self.edit("replyIssue", bookRev=1, id=key, state="closed", note="Skipped")
        # Fill both limits before the final repair and recheck.
        rows = issues["entries"]
        rows[0]["thread"] *= 200
        with self.st.db:
            self.st.sql("UPDATE notebooks SET body=? WHERE scope=?",
                        encode(rows), "qc." + self.key)
        with self.assertRaisesRegex(Problem, "200 notes"):
            self.edit("replyIssue", bookRev=1, id=key, state="open", note="More")
        from unittest.mock import patch
        limit = patch.object(notes, "MAX_NOTEBOOK_BYTES", len(encode(rows).encode()))
        limit.start()
        self.addCleanup(limit.stop)
        self.edit("replyIssue", bookRev=1, id=key, state="recheck", note="Retaken")
        self.assertEqual(notes.blockers(self.st, self.key), 1)
        self.edit("replyIssue", bookRev=2, id=key, state="closed", note="Auditioned")
        self.assertEqual(notes.blockers(self.st, self.key), 0)
        self.assertEqual(notes.review_tasks(self.st)["total"], 0)
        self.assertEqual(len(notes.book(self.st, "qc." + self.key)["entries"][0]["thread"]), 202)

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
        ep = self.edit(
            "restorePoint", seq=self.history()["points"][0]["seq"], checked=True
        )
        self.assertFalse(
            ep["signatures"] or ep["draft"]["cast"] or ep["draft"]["selected"]
        )
        for i in range(36):
            self.edit("delivery", goal=["picture", "english"][i % 2])
        self.assertEqual(
            self.st.sql(
                "SELECT count(*) FROM edit_states WHERE stack='undo'"
            ).fetchone()[0],
            30,
        )
        self.st.sql(
            "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs) "
            "VALUES('test',?,1,'sample','queued','','','')",
            self.key,
        )
        with self.assertRaises(Problem):
            self.edit("undoEdit", seq=self.history()["undo"]["seq"], checked=True)
