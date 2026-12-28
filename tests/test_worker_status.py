"""Worker capacity checks remain advisory. Recovery requires an explicit resume."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from desk import operations, practice, providers
from desk.core import Problem
from desk.store import Store


class WorkerStatus(TestCase):
    def test_stopping_worker_keeps_progress_age_until_finished(self):
        from unittest.mock import Mock

        with TemporaryDirectory() as root, closing(Store(Path(root))) as st:
            ep = practice.create(st, b"probe fixture")
            key = st.enqueue(ep["id"], ep["rev"], "probe")
            job = st.claim()
            runner = Mock(fault=None, stopping=False, last_progress=10)
            runner.task.done.return_value = False
            maintenance = Mock(busy=False)
            maintenance.summary.return_value = dict(recent=[], current=None)
            with patch("desk.operations.time.monotonic", return_value=2010):
                st.cancel(key)
                self.assertEqual(st.job_state(key), "stopping")
                self.assertEqual(
                    operations.measure(st, runner, maintenance)[
                        "seconds_since_progress"
                    ],
                    2000,
                )
                st.finish(job, "cancelled", "Stopped")
                self.assertEqual(
                    operations.measure(st, runner, maintenance)[
                        "seconds_since_progress"
                    ],
                    0,
                )

    def test_manual_and_cpu_voice_skip_gpu(self):
        with patch("desk.providers.vram") as gpu:
            for configs in ({}, {"kokoro": {}}):
                self.assertEqual(providers.capacity(configs), {"freeMiB": None, "minimumMiB": {}})
            gpu.assert_not_called()

    def test_registered_only_and_unknown(self):
        configs = {"anime6b": {}, "whisper": {}, "qwen": {}}
        with patch("desk.providers.vram", return_value=4700) as gpu:
            result = providers.capacity(configs)
            gpu.assert_called_once_with(0)
        self.assertEqual(result["freeMiB"], 4700)
        self.assertEqual(result["minimumMiB"], {"anime6b": 4608, "whisper": 6200, "qwen": 9600})
        with patch("desk.providers.vram", side_effect=Problem("Unavailable")):
            self.assertIsNone(providers.capacity(configs)["freeMiB"])

    def test_only_running_job_at_crash_pauses_worker(self):
        with TemporaryDirectory() as root:
            st = Store(Path(root))
            try:
                ep = practice.create(st, b"probe fixture")
                old = st.enqueue(ep["id"], ep["rev"], "probe")
                self.assertEqual(st.claim()["id"], old)
            finally:
                st.close()
            st = Store(Path(root))
            try:
                self.assertTrue(st.paused())
                self.assertEqual(st.job(old)["state"], "interrupted")
                other = st.episode(ep["project"], {"name": "Other"})
                with st.db:
                    st.db.executemany(
                        "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs) "
                        "VALUES(?,?,1,'probe','cancelled','time','fixture','{}')",
                        [(str(i), other["id"]) for i in range(205)],
                    )
                self.assertEqual(st.overview()["jobs"][-1]["id"], old)
                new = st.retry(old)
                self.assertNotIn(old, [j["id"] for j in st.overview()["jobs"]])
                self.assertIsNone(st.claim())
                self.assertEqual(st.job(new)["previous"], old)
                st.pause(False)
                self.assertEqual(st.claim()["id"], new)
                with self.assertRaisesRegex(Problem, "newer attempt"):
                    st.retry(old)
            finally:
                st.close()
