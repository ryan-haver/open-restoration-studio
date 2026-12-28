"""Exercise shared read-only disc intake without real episodes or a DVD decoder."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from desk import backup
from desk.core import Problem, code, digest, encode
from desk.intake import inventory, pick
from desk.store import Store


class DiscIntake(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.st = Store(Path(tmp.name))
        self.addCleanup(self.st.close)
        self.project = self.st.project(dict(name="Show", mode="manual", language="English"))["id"]
        inbox = self.st.root / "inbox"
        self.path = inbox / "Disc.ISO"
        self.path.write_bytes(b"synthetic mapping fixture")
        self.asset = pick(inbox, inventory(inbox)[0]["id"], code())

    def test_stale_batch_inventory_does_not_bind_a_replaced_source(self):
        inbox = self.path.parent
        entries = {item["id"]: item for item in inventory(inbox)}
        self.path.write_bytes(b"replacement")
        with self.assertRaisesRegex(Problem, "changed"):
            pick(inbox, next(iter(entries)), code(), entries)

    def test_titles_share_only_original(self):
        created = self.st.disc_titles(self.project, self.asset, [1, 3, 99])
        eps = [self.st.get(x["episode"]) for x in created]
        self.assertEqual([e["draft"]["title"] for e in eps], [1, 3, 99])
        self.assertEqual(len({e["draft"]["source"] for e in eps}), 3)
        for e in eps:
            self.assertFalse(e["draft"]["confirmed"])
            self.assertEqual(self.st.view(e["id"])["assets"][0]["sha"], self.asset["sha"])
        self.assertFalse(self.st.overview()["jobs"])
        self.assertEqual(self.path.read_bytes(), b"synthetic mapping fixture")

    def test_shared_restore_hashes_once_and_rechecks_each_restore(self):
        self.st.disc_titles(self.project, self.asset, [1, 2, 3, 4])
        with patch.object(backup, "digest", wraps=digest) as read:
            result = backup.check_contents(self.st.root)
            self.assertEqual(result["episodes"], 4)
            read.assert_called_once_with(self.path)
        self.path.write_bytes(b"different bytes")
        with self.assertRaisesRegex(Problem, "readback"):
            backup.check_contents(self.st.root)

    def test_shared_restore_cannot_skip_conflicting_digests(self):
        self.st.disc_titles(self.project, self.asset, [1, 2])
        key = self.st.sql(
            "SELECT id FROM assets ORDER BY rowid DESC LIMIT 1"
        ).fetchone()[0]
        item = self.st.data("assets", key)
        with self.st.db:
            self.st.sql(
                "UPDATE assets SET data=? WHERE id=?",
                encode(dict(item, sha="a" * 64)),
                key,
            )
        with self.assertRaisesRegex(Problem, "readback"):
            backup.check_contents(self.st.root)

    def test_invalid_and_partial_import(self):
        for titles in ([], [False], [1, 1], [0], [100], ["1"], list(range(1, 42))):
            with self.assertRaises(Problem):
                self.st.disc_titles(self.project, self.asset, titles)
        with self.assertRaises(Problem):
            self.st.disc_titles(self.project, dict(self.asset, file="film.mkv"), [2])
        real = self.st._attach
        calls = []

        def fail(*args):
            if calls:
                raise Problem("Interrupted")
            calls.append(True)
            return real(*args)

        with patch.object(self.st, "_attach", side_effect=fail), self.assertRaises(Problem):
            self.st.disc_titles(self.project, self.asset, [2, 3])
        self.assertFalse(self.st.overview()["episodes"])
        self.assertEqual(self.st.sql("SELECT count(*) FROM assets").fetchone()[0], 0)
