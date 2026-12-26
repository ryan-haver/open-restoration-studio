"""Shot checks use absolute frames and survive a restart without signing a new edition."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desk import inspection, treatments
from desk.core import Problem, Conflict, code, encode, now
from desk.store import Store


class Review(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.st = Store(self.path)
        self.addCleanup(lambda: self.st.close())
        proj = self.st.project(dict(name="Series", language="Cantonese", mode="manual"))
        ep = self.st.episode(proj["id"], {"name": "Sample"})
        self.key = ep["id"]
        self.ref = dict(
            clock=dict(frames=3000), suggested=[25, 40, 55], localSize=[720, 576]
        )
        self.sample = dict(
            clock=dict(frames=32),
            range=[30, 62],
            warnings=[
                dict(shot=0, frame=f, kind="fine lines") for f in (40, 41, 41, 54)
            ],
        )
        self.publish("conform", self.ref)
        self.publish("sample", self.sample)

    def publish(self, kind, data):
        # Build immutable job records without encoding a movie in a unit test.
        ep = self.st.get(self.key)
        jid = code()
        with self.st.db:
            self.st.sql(
                "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
                "VALUES (?,?,?,?,'done',?,'fixture',?,?)",
                jid,
                self.key,
                ep["rev"],
                kind,
                now(),
                encode(ep),
                encode(data),
            )
            self.st.invalidate(ep, kind)
            ep["versions"][kind] = jid
            self.st.update(ep, "fixture", {"id": jid})

    def read(self):
        return self.st.get(self.key)

    def act(self, command, **opts):
        ep = self.read()
        return self.st.change(self.key, ep["rev"], command, opts)

    def plan(self):
        ep = self.read()
        return inspection.plan(ep, self.st.results(ep))

    def mark(self, shot, **changes):
        q = self.plan()
        row = next(r for r in q["rows"] if r["shot"] == shot)
        return self.act(
            "reviewShot",
            **(
                dict(
                    job=q["job"],
                    name="Tester",
                    verdict="checked",
                    checked=True,
                    shot=shot,
                    frame=row["first"],
                    seen=[],
                    note="",
                )
                | changes
            ),
        )

    def sign(self):
        q = self.plan()
        return self.act(
            "signPicture",
            job=q["job"],
            stage=q["stage"],
            checked=True,
            name="Operator",
            note="Overall view",
        )

    def finish(self):
        self.mark(2)
        self.mark(3, note="Brows intact.", seen=[40, 41, 54])
        self.mark(4)
        return self.sign()

    def test_half_open_ranges_and_chunk_flags(self):
        q = self.plan()
        self.assertEqual(q["basis"], "suggested")
        self.assertEqual(
            q["rows"],
            [
                dict(shot=2, first=30, end=40, flags=[]),
                dict(shot=3, first=40, end=55, flags=[0, 1, 2, 3]),
                dict(shot=4, first=55, end=62, flags=[]),
            ],
        )
        with self.assertRaises(Problem):
            self.mark(2, frame=40)
        with self.assertRaises(Problem):
            self.mark(4, frame=62)
        with self.assertRaises(Problem):
            self.mark(2, frame=False)
        with self.assertRaises(Problem):
            self.mark(2, seen=[40])
        with self.assertRaises(Problem):
            self.mark(2, job=code())
        with self.assertRaises(Problem):
            self.mark(2, name="  ")
        self.assertNotIn("inspections", self.read())

    def test_overall_note_cannot_bypass_flags_or_clean_shots(self):
        self.assertRaises(Problem, self.sign)
        for wrong in ([], [40, 41], [40, 40, 41, 54], [40, 41, 54, 55], [40, 41, 54.0]):
            self.assertRaises(Problem, self.mark, 3, seen=wrong, note="Checked")
        self.assertRaises(Problem, self.mark, 3, seen=[40, 41, 54], note=" ")
        self.assertRaises(
            Problem, self.mark, 3, seen=[40, 41, 54], note="Test", checked=False
        )
        self.mark(3, seen=[40, 41, 54], note="Checked")
        self.mark(4)
        self.assertRaises(Problem, self.sign)
        self.mark(2, verdict="repair", note="Lost a blink.", checked=False)
        self.assertEqual(inspection.summary(self.read()), dict(checked=2, repair=1))
        self.assertRaises(Problem, self.sign)
        self.assertRaises(Problem, self.mark, 2)
        self.mark(2, note="Verified the held drawing against the source.")
        e = self.sign()
        self.assertEqual(e["signatures"]["sample"]["inspection"]["count"], 3)
        self.assertTrue(treatments.signed(e, "sample"))
        self.assertRaises(Problem, self.mark, 2)
        e["inspections"]["sample"]["2"]["note"] = "Changed after approval"
        self.assertFalse(treatments.signed(e, "sample"))

    def test_no_sample_credit_for_render_or_replacement(self):
        signed = self.finish()
        data = dict(
            clock=dict(frames=3000),
            range=[0, 3000],
            warnings=[dict(shot=0, frame=2500)],
        )
        self.publish("render", data)
        self.assertTrue(treatments.signed(self.read(), "sample"))
        self.assertRaises(Problem, self.sign)
        self.assertRaises(Problem, self.mark, 4, job=signed["versions"]["sample"])
        for i in (1, 2, 3):
            self.mark(i)
        self.mark(4, frame=2500, note="Fine lines checked", seen=[2500])
        final = self.sign()
        self.assertTrue(treatments.signed(final, "picture"))
        rev = final["rev"]
        self.act("reopenPicture", job=self.plan()["job"], confirmed=True)
        self.assertRaises(Conflict, self.st.change, self.key, rev, "reviewShot", {})
        self.assertNotIn("picture", self.read()["signatures"])
        self.assertRaises(Problem, self.sign)
        self.assertEqual(
            self.st.sql(
                "SELECT count(*) FROM decisions WHERE event='reviewShot'"
            ).fetchone()[0],
            7,
        )
        self.mark(1)
        self.publish("render", data)
        self.assertNotIn("render", self.read().get("inspections", {}))
        self.assertTrue(treatments.signed(self.read(), "sample"))

    def test_persistence_history_and_fork(self):
        self.mark(2)
        self.st.close()
        self.st = Store(self.path)
        self.assertEqual(inspection.summary(self.read()), {"checked": 1, "repair": 0})
        self.assertNotIn("inspections", self.st.overview()["episodes"][0])
        self.finish()
        prior = self.plan()["job"]
        self.publish("sample", self.sample)
        self.assertRaises(Problem, self.sign)
        self.act("fork", id=prior)
        self.assertEqual(self.plan()["job"], prior)
        self.assertIsNone(inspection.summary(self.read()))
        self.assertRaises(Problem, self.sign)

    def test_incomplete_automatic_cut_list_cannot_be_signed(self):
        e = self.finish()
        results = self.st.results(e)
        results["conform"]["truncated"] = True
        self.assertRaises(Problem, inspection.seal, e, results, "sample")
        e["draft"]["ranges"] = [
            dict(first=a, end=b)
            for a, b in [(0, 25), (25, 40), (40, 55), (55, 3000)]
        ]
        self.assertEqual(inspection.seal(e, results, "sample")["basis"], "edited")

    def test_prior_signature_is_not_relabelled(self):
        ep = self.finish()
        ep["signatures"]["sample"].pop("inspection")
        ep.pop("inspections")
        self.assertTrue(treatments.signed(ep, "sample"))
        self.assertIsNone(inspection.summary(ep))

    def test_shots_override_suggestions_and_preserve_absolute_origin(self):
        e = self.read()
        e["draft"]["ranges"] = [dict(first=0, end=41), dict(first=41, end=3000)]
        data = self.st.results(e)
        self.assertEqual(inspection.plan(e, data)["rows"][1]["flags"], [1, 2, 3])
        for bad in (dict(first=42, end=3000), dict(first=41, end=2999)):
            copy = deepcopy(e)
            copy["draft"]["ranges"][1] = bad
            self.assertRaises(Problem, inspection.plan, copy, data)
        data["sample"]["warnings"].append(dict(frame=62))
        self.assertRaises(Problem, inspection.plan, e, data)
