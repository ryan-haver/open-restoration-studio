"""Dashboard refresh, recording reuse and image-detail regression tests."""

from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from desk import casting, detail, master, routing
from desk.core import Problem, code, encode, master_digest
from desk.store import Store


class Dashboard(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.st = Store(Path(tmp.name))
        self.addCleanup(self.st.close)
        self.project = self.st.project(
            dict(name="Series", language="Source", mode="manual")
        )
        self.ep = self.st.episode(self.project["id"], dict(name="First"))
        self.reads = []
        self.st.db.set_trace_callback(self.trace)

    def trace(self, statement):
        if statement.startswith("SELECT"):
            self.reads.append(statement.split(" WHERE ")[0])

    def job(self, kind, result):
        job = code()
        with self.st.db:
            self.st.sql(
                "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
                "VALUES(?,?,1,?,'done','time','fixture',?,?)",
                job,
                self.ep["id"],
                kind,
                encode(self.ep),
                encode(result),
            )
        return job

    def cards(self):
        self.reads.clear()
        return self.st.overview()["episodes"]

    def test_refresh_reads_only_changed_drafts_and_keeps_live_routes(self):
        for i in range(2, 79):
            self.st.episode(self.project["id"], dict(name=f"Episode {i}"))
        draft = "SELECT data FROM episodes"
        first = self.cards()
        self.assertEqual(len(first), 78)
        self.assertEqual(self.reads.count(draft), 1)
        first[-1]["versions"]["sample"] = "not persisted"
        with self.st.db:
            routing.route(
                self.st, self.ep["id"], "review", "picture", "Check fine lines"
            )
        last = self.cards()[-1]
        self.assertNotIn("sample", last["versions"])
        self.assertEqual(last["route"]["detail"], "Check fine lines")
        self.assertNotIn(draft, self.reads)
        with self.st.db:
            self.ep["name"] = "Revised"
            self.st.update(self.ep, "rename", {})
        self.assertEqual(self.cards()[-1]["name"], "Revised")
        self.assertEqual(self.reads.count(draft), 1)
        self.assertEqual(len(self.st._cards), 78)

    def test_rolled_back_revision_can_be_reused(self):
        self.cards()
        with self.assertRaisesRegex(RuntimeError, "undo"), self.st.db:
            self.ep["name"] = "Discard"
            self.st.update(self.ep, "rename", {})
            self.assertEqual(self.cards()[0]["name"], "Discard")
            raise RuntimeError("undo")
        ep = self.st.get(self.ep["id"])
        self.assertEqual(self.cards()[0]["name"], "First")
        with self.st.db:
            ep["name"] = "Keep"
            self.st.update(ep, "rename", {})
        self.assertEqual(self.cards()[0]["name"], "Keep")

    def approved(self):
        result = dict(
            passed=True,
            masterSha256="e" * 64,
            masterBytes=123,
            files={
                "master.mkv": dict(sha="e" * 64, size=123),
                "verification.json": dict(sha="d" * 64),
            },
            goal="picture",
            decisions=master.signed_inputs(self.ep),
        )
        job = self.job("master", result)
        self.ep["versions"]["master"] = job
        self.ep["signatures"]["release"] = dict(
            digest=master_digest(self.ep),
            verification="d" * 64,
            file="e" * 64,
            rightsConfirmed=True,
            tracksChecked=True,
        )
        with self.st.db:
            self.st.update(self.ep, "release", {})
        self.assertIn("release", self.cards()[0]["signatures"])
        return job, result

    def test_approval_requires_matching_files_and_decisions_on_every_refresh(self):
        job, result = self.approved()
        for changed in (
            dict(masterBytes=321),
            dict(masterSha256="b" * 64),
            dict(passed=False),
            dict(goal="dub"),
            dict(decisions="x"),
            dict(files=result["files"] | {"verification.json": dict(sha="f" * 64)}),
        ):
            with self.subTest(change=changed), self.st.db:
                self.st.sql(
                    "UPDATE jobs SET result=? WHERE id=?", encode(result | changed), job
                )
            for row in (self.cards()[0], self.st.get(self.ep["id"])):
                self.assertNotIn("release", row["signatures"])
        with self.st.db:
            self.st.sql("UPDATE jobs SET result=? WHERE id=?", encode(result), job)
        self.assertIn("release", self.cards()[0]["signatures"])

    def test_stale_input_signature_is_not_an_approval(self):
        self.approved()
        self.ep["draft"]["styled"] = True
        with self.st.db:
            self.st.update(self.ep, "edit", {})
        for row in (self.cards()[0], self.st.get(self.ep["id"])):
            self.assertNotIn("release", row["signatures"])

    def test_job_evidence_rechecked_without_revision_change(self):
        job, _ = self.approved()
        with self.st.db:
            self.st.sql("UPDATE jobs SET state='failed' WHERE id=?", job)
        self.assertEqual(self.st.job_state(job), "failed")
        for row in (self.cards()[0], self.st.get(self.ep["id"])):
            self.assertNotIn("release", row["signatures"])
            self.assertNotIn("master", row["versions"])
        with self.assertRaises(Problem):
            self.st.results(self.ep)

    def test_result_batches_include_last_key(self):
        job = self.job("take", {"takes": []})
        self.reads.clear()
        rows = list(self.st.result_rows([code() for _ in range(500)] + [job]))
        self.assertEqual(len(self.reads), 2)
        self.assertEqual([row["id"] for row in rows], [job])
        self.assertNotIn("inputs", rows[0].keys())

    def test_mix_reads_one_session_once_and_verifies_each_take(self):
        draft = self.ep["draft"]
        takes = []
        for i in range(20):
            cue = dict(id=code(), speaker="Test", en=f"Line {i}", kind="dialogue")
            draft["cues"].append(cue)
            takes.append(
                dict(
                    cue=cue["id"],
                    file=f"take-{i}.wav",
                    sha="f" * 64,
                    basis=casting.line_basis(self.ep, cue),
                    kind="recorded",
                )
            )
        job = self.job("take", dict(takes=takes))
        for take in takes:
            draft["selected"][take["cue"]] = dict(take, source="recorded", job=job)
        self.reads.clear()
        casting.spec_inputs(self.st, self.ep, "mix")
        self.assertEqual(len(self.reads), 1)
        selected = draft["selected"][takes[-1]["cue"]]
        for key in ("file", "basis", "sha", "job"):
            with (
                self.subTest(key=key),
                patch.dict(selected, {key: code()}),
                self.assertRaises(Problem),
            ):
                casting.spec_inputs(self.st, self.ep, "mix")


class Detail(TestCase):
    def assess(self, extra):
        count = 32 * 32
        before = [bytes(count) for _ in extra]
        after = [bytes([15]) * n + bytes([14]) * (count - n) for n in extra]
        clock = dict(firstPTS=0, timebase=[1, 1000], fps=[25, 1])
        with patch.object(
            detail, "decoding", side_effect=[nullcontext(before), nullcontext(after)]
        ):
            return detail.assess("source", clock, 0, len(extra), "render", (32, 32), [])

    def test_source_aware_temporal_flags(self):
        def flags(src, out):
            def frames(levels):
                return [bytes([v])*1024 for v in levels]
            clock = dict(firstPTS=0,timebase=[1,1000],fps=[25,1])
            with patch.object(detail,"decoding",side_effect=[
                nullcontext(frames(src)),nullcontext(frames(out))
            ]):
                report = detail.assess("before",clock,0,len(src),"after",(32,32),[])
            return {r["kind"]:r["frame"] for r in report["alerts"]}

        self.assertFalse(flags([0,0,0,255,255],[0,0,0,255,255]))
        self.assertEqual(flags([50,80,110],[50,50,50])["possible freeze"],1)
        changed = flags([80,80,80],[80,0,80])
        self.assertEqual(changed["new black frame"],1)
        self.assertEqual(changed["luma jump"],1)
        self.assertEqual(changed["new clipped levels"],1)

    def test_same_rounded_score_still_identifies_worst_frame(self):
        report = self.assess([0, 20, 5])
        self.assertEqual(report["worst"][0]["frame"], 1)
        self.assertEqual(report["alerts"], [])

    def test_close_scores_do_not_hide_real_crossing(self):
        report = self.assess([0, 30, 10])
        self.assertEqual(report["alerts"][0]["frame"], 1)
        self.assertGreater(report["alerts"][0]["score"], 0.055)
