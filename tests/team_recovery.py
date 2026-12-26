"""Rehearse an independent sign-off, cold restore and recall of synthetic media."""

import argparse
import asyncio
import json
import os
import secrets
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from desk_regression import change, checked
from dialogue_cases import english, start

from desk import backup
from desk.core import digest, master_digest
from desk.http import RUNNER, STORE, board
from desk.operations import audit
from desk.store import Store
from studio_access import CURRENT


async def exercise(path):
    secret = secrets.token_urlsafe(48)
    policy = path / "team.json"
    policy.write_text(
        json.dumps(
            {"gatewayKey": secret, "members": {"writer": "editor", "peer": "approver"}}
        )
    )
    src = path / "workspace"
    src.mkdir()
    with patch.dict(os.environ, STUDIO_TEAM_FILE=str(policy)):
        app = board(src, src / "inbox", ["127.0.0.1"])
    async with TestClient(TestServer(app)) as c:
        st = app[STORE]
        q = app[RUNNER]
        actor = CURRENT.set({"id": "writer", "role": "editor"})
        try:
            e = await start(st, q, "manual")
            e = await english(st, q, e, {})
            e = change(st, e, "delivery", goal="english", audioTag="yue", styled=False)
            e = await checked(st, q, e, "master")
        finally:
            CURRENT.reset(actor)
        r = st.results(e)["master"]
        att = {
            "action": "approve",
            "rev": e["rev"],
            "name": "local label",
            "digest": master_digest(e),
            "checked": True,
            "compared": True,
            "rights": True,
            "playback": "Synthetic fixture only",
            "verification": r["files"]["verification.json"]["sha"],
        }
        for who, expected in [("writer", 403), ("peer", 200)]:
            headers = {
                "Origin": str(c.make_url("/")).rstrip("/"),
                "X-Studio-User": who,
                "X-Studio-Gateway": secret,
                "X-Desk-Key": st.guard,
            }
            response = await c.post(
                "/v1/episodes/" + e["id"] + "/action", json=att, headers=headers
            )
            assert response.status == expected, (response.status, await response.text())
        assert st.get(e["id"])["signatures"]["release"]["name"] == "peer"
        assert audit(st, 0)["events"][-1]["actor"]["id"] == "peer"
    archive = path / "workspace.zip"
    snap = backup.create(src, src / "inbox", archive)
    restored = path / "restored"
    src.rename(path / "offline")
    begin = time.monotonic()
    check = backup.restore(archive, restored, snap["sha256"])
    assert check == {"episodes": 1, "approved": 1}
    copy = Store(restored)
    try:
        episode = copy.get(e["id"])
        master = restored / "editions" / episode["versions"]["master"] / "master.mkv"
        assert episode["signatures"]["release"]["name"] == "peer"
        assert (
            digest(master)
            == r["masterSha256"]
            == episode["signatures"]["release"]["file"]
        )
        elapsed = time.monotonic() - begin
        current = change(copy, episode, "mode", mode="assisted")
        assert "release" not in current["signatures"]
        transition = audit(copy, 0)["events"][-1]["transition"]
        assert transition["revoked"] == r["masterSha256"]
        return {
            "synthetic": True,
            "approvedByPeer": True,
            "sameMaster": True,
            "restoreSeconds": round(elapsed, 3),
            "recallMatched": True,
            "archiveBytes": snap["size"],
        }
    finally:
        copy.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions.")
    with tempfile.TemporaryDirectory(dir=args.report.parent) as tmp:
        report = asyncio.run(exercise(Path(tmp)))
    print(report)
    with args.report.open("x") as out:
        json.dump(report, out, indent=2)
