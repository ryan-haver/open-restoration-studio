"""Review-copy publication, interruption and lease isolation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from desk import conversions
from desk.core import MIB, Conflict, Problem, code, digest, record


class Conversion(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    async def test_stop_after_release_withdrawal_or_changed_bytes(self):
        source = self.root / "example"
        source.write_bytes(bytes(MIB + 14))
        meta = dict(sha=digest(source), size=source.stat().st_size)
        received = []

        async def send(block):
            received.append(len(block))

        def current():
            if received:
                raise Conflict("withdrawn")

        with self.assertRaises(Conflict):
            await conversions.stream(source, meta, send, current)
        self.assertEqual(received, [MIB])
        received.clear()
        with self.assertRaises(Problem):
            await conversions.stream(source, dict(meta, sha="different"), send, lambda: None)
        self.assertEqual(received, [MIB])
        received.clear()
        await conversions.stream(source, meta, send, lambda: None)
        self.assertEqual(received, [MIB, 14])

    def test_crash_holds_conversion_scratch_until_confirmed(self):
        from contextlib import closing
        from desk.store import Store

        job = dict(id=code(), kind="export_screening", lease=code())
        with closing(Store(self.root)) as st:
            project = st.project(dict(name="Work", language="English", mode="manual"))["id"]
            episode = st.episode(project, dict(name="One"))
            with st.db:
                st.sql(
                    "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,lease) "
                    "VALUES(?,?,1,?,'running','','','',?)",
                    job["id"], episode["id"], job["kind"], job["lease"],
                )
        attempt = self.root / "attempts" / job["id"]
        scratch = attempt / ("convert-" + job["lease"])
        scratch.mkdir(parents=True)
        record(attempt / "input.json", job)
        with closing(Store(self.root)) as st:
            self.assertTrue(st.paused())
            self.assertEqual(st.hold(), job["id"])
            with self.assertRaises(Problem):
                st.acknowledge(job["id"], False)
            self.assertTrue(scratch.exists())
            st.acknowledge(job["id"], True)
            self.assertFalse(scratch.exists())
            self.assertTrue(st.paused())
            self.assertIsNone(st.hold())
            self.assertEqual(st.job_state(job["id"]), "interrupted")

    def test_cancelled_attempt_preserves_evidence_and_unrelated_files(self):
        job = dict(id=code(), kind="export_frames", lease=code())
        attempt = self.root / "attempts" / job["id"]
        scratch = attempt / ("convert-" + job["lease"])
        scratch.mkdir(parents=True)
        (scratch / "frame-00000001.png").write_bytes(bytes(24))
        output = attempt / "output"
        output.mkdir()
        (output / "derivative.zip").write_bytes(bytes(150))
        record(attempt / "input.json", job)
        extra = output / "notes.txt"
        extra.write_text("keep")
        with self.assertRaises(Problem):
            conversions.clean_stage(self.root, dict(job, lease=code()))
        self.assertTrue(scratch.is_dir())
        conversions.clean_stage(self.root, job)
        self.assertFalse(scratch.exists())
        self.assertEqual(list(output.iterdir()), [extra])
        self.assertTrue((attempt / "input.json").exists())
