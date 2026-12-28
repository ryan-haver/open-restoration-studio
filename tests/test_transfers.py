"""Interruption, retry, revision binding and corruption checks for source intake."""
import asyncio
import threading
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from desk.core import Conflict, Problem, code
from desk.store import Store
from desk.transfers import append, transfer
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

    async def send(self, operation, offset=0, block=b"", source=b"test123", rev=1):
        manifest = sha256(sha256(source[:4]).digest() + sha256(source[4:]).digest()).hexdigest()
        req = SimpleNamespace(
            query=dict(transfer=operation, offset=offset, size=len(source), name="source.mkv",
                       sha=sha256(block).hexdigest(), manifest=manifest),
            headers={}, content_length=len(block),
            content=SimpleNamespace(readexactly=AsyncMock(return_value=block)),
        )
        return await transfer(req, self.store, self.episode, rev)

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

    async def test_aged_copy_discard_is_scoped_not_resumable(self):
        await self.send("block", 0, b"test")
        partial = next((self.root / "receiving").iterdir())
        with self.store.db:
            self.store.update(self.store.get(self.episode), "edit", {})
        with self.assertRaises(Conflict):
            await self.send("block", 4, b"123")
        status = await self.send("status", rev=2)
        self.assertEqual(status, dict(offset=0, stale=dict(revision=1, bytes=4)))
        with self.assertRaises(Problem):
            await self.send("block", 4, b"123", rev=2)
        await self.send("discard", source=b"test124")
        token = CURRENT.set({"role": "editor", "id": "second"})
        try:
            self.assertEqual(await self.send("status", rev=2), dict(offset=0))
            await self.send("discard")
        finally:
            CURRENT.reset(token)
        self.assertEqual(partial.read_bytes(), b"test")
        await self.send("block", 0, b"test", rev=2)
        await self.send("discard", rev=1)
        self.assertFalse(partial.exists())
        self.assertEqual(await self.send("status", rev=2), dict(offset=4))

    async def test_space_pressure_leaves_partial_discard_available(self):
        await self.send("block", 0, b"test")
        part = next((self.root / "receiving").iterdir())
        with patch("desk.transfers.space", side_effect=Problem("Full")):
            self.assertEqual(await self.send("status"), {"offset": 4, "blocked": "Full"})
            part.write_bytes(b"t")
            self.assertEqual(await self.send("status"), {"offset": 0, "partial": True, "blocked": "Full"})
            with self.assertRaises(Problem):
                await self.send("block", 0, b"test")
            self.assertEqual(await self.send("discard"), {"offset": 0})
            self.assertFalse(part.exists())

    async def test_placed_copy_can_only_be_verified_and_attached(self):
        await self.send("block", 0, b"test")
        await self.send("block", 4, b"123")
        with patch.object(self.store, "asset", side_effect=RuntimeError("interrupted")), self.assertRaises(RuntimeError):
            await self.send("finish")
        self.store.close()
        self.store = Store(self.root)
        self.assertEqual(await self.send("status"), dict(offset=7, verifyOnly=True))
        with self.assertRaisesRegex(Problem, "verification"):
            await self.send("discard")
        with self.assertRaises(Problem):
            await self.send("block", 0, b"test")
        self.assertEqual(await self.send("finish"), dict(complete=True, rev=2, offset=7))
        self.assertEqual(next((self.root / "assets").iterdir()).read_bytes(), b"test123")

    async def test_disconnect_drains_writer_before_unlock(self):
        loop = asyncio.get_running_loop()
        main = threading.get_ident()
        entered, leave = asyncio.Event(), threading.Event()
        lock = asyncio.Lock()

        def delayed(*args):
            self.assertNotEqual(main, threading.get_ident())
            loop.call_soon_threadsafe(entered.set)
            self.assertTrue(leave.wait(5))
            return append(*args)

        async def send_locked():
            async with lock:
                return await self.send("block", 0, b"test")

        with patch("desk.transfers.append", delayed):
            request = asyncio.create_task(send_locked())
            try:
                await asyncio.wait_for(entered.wait(), 3)
                for _ in range(2):
                    request.cancel()
                    await asyncio.sleep(0)
                    self.assertTrue(lock.locked())
                    self.assertFalse(request.done())
            finally:
                leave.set()
            with self.assertRaises(asyncio.CancelledError):
                await request
        self.assertFalse(lock.locked())
        self.assertEqual(await self.send("status"), dict(offset=4))
