"""Interruption, retry, revision binding and corruption checks for source intake."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from desk.core import Conflict, Problem, code
from desk.store import Store
from desk.transfers import transfer
from studio_access import CURRENT


class Transfers(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch("desk.transfers.BLOCK", 4))
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root)
        self.addCleanup(lambda: self.store.close())
        self.episode = self.store.setup_project(dict(
            name="Example", mode="manual", language="English", episode="One", requestId=code()
        ))["episode"]

    async def send(self, operation, offset=0, block=b"", source=b"test123"):
        manifest = sha256(sha256(source[:4]).digest() + sha256(source[4:]).digest()).hexdigest()
        req = SimpleNamespace(
            query=dict(transfer=operation, offset=offset, size=len(source), name="source.mkv",
                       sha=sha256(block).hexdigest(), manifest=manifest),
            headers={}, content_length=len(block),
            content=SimpleNamespace(readexactly=AsyncMock(return_value=block)),
        )
        return await transfer(req, self.store, self.episode, 1)

    async def test_resume_after_restart_and_retry_after_lost_commit_response(self):
        await self.send("block", 0, b"test")
        self.store.close()
        self.store = Store(self.root)
        self.assertEqual(await self.send("status"), {"offset": 4})
        self.assertEqual(await self.send("block", 0, b"test"), {"offset": 4})
        with self.assertRaises(Problem):
            await self.send("block", 0, b"ever")
        self.assertEqual(await self.send("status", source=b"test124"), {"offset": 0})
        token = CURRENT.set({"role": "editor", "id": "second"})
        try:
            self.assertEqual(await self.send("status"), {"offset": 0})
        finally:
            CURRENT.reset(token)
        await self.send("block", 4, b"123")
        done = await self.send("finish")
        self.assertEqual(done, dict(complete=True, rev=2, offset=7))
        self.assertEqual(await self.send("finish"), done)
        self.assertEqual(len(list((self.root / "assets").iterdir())), 1)
        self.assertEqual(next((self.root / "assets").iterdir()).read_bytes(), b"test123")
        with self.assertRaises(Conflict):
            await self.send("block", 0, b"test", b"test124")

    async def test_short_tail_and_corruption_before_publication(self):
        with self.assertRaises(Problem):
            await self.send("block", 4, b"123")
        await self.send("block", 0, b"test")
        part = next((self.root / "receiving").iterdir())
        part.write_bytes(b"test1")
        self.assertEqual(await self.send("status"), dict(offset=4))
        await self.send("block", 4, b"123")
        part.write_bytes(b"lost123")
        with self.assertRaises(Problem):
            await self.send("finish")
        self.assertEqual(self.store.get(self.episode)["rev"], 1)
        self.assertEqual(await self.send("discard"), dict(offset=0))
        self.assertFalse(part.exists())
