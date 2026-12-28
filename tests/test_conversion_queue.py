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
