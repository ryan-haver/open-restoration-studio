"""End-to-end one-writer proof with independent episodes, intentional stops and a cold restore."""

from __future__ import annotations
import argparse
import asyncio
from pathlib import Path
import time

from desk import backup, language, routing, reuse
from desk.core import Problem, digest, master_digest, record
from desk.providers import configured
from desk.runner import Runner
from desk.store import Store
from desk_proofs import rejects
from desk_regression import change, checked, accept, media
from dialogue_cases import (
    start,
    english,
    perform,
    finish_mix,
    make_source,
    signature,
    cast,
    speech,
)
from master_cases import read_all


async def reach(st, q, key, test, why, limit=470):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if q.task.done():
            q.task.result()
        e = st.get(key)
        if test(e):
            return e
        row = routing.status(st, key)
        if row and row["blocked"]:
            raise AssertionError((why, row))
        await asyncio.sleep(0.08)
    raise TimeoutError((why, routing.status(st, key)))


async def version(st, q, e, stage):
    q.notify()
    return await reach(st, q, e["id"], lambda ep: stage in ep["versions"], stage)


def sign_release(st, e):
    r = st.results(e)["master"]
    checked = dict(
        name="Fixture reviewer",
        digest=master_digest(e),
        checked=True,
        compared=True,
        rights=True,
        playback="Generated test only, no real release",
        verification=r["files"]["verification.json"]["sha"],
    )
    for name in ("checked", "compared", "rights", "verification", "digest"):
        rejects(Problem, change, st, e, "approve", **(checked | {name: False}))
    return change(st, e, "approve", **checked)


def enable(st, e, **options):
    claim = dict(by="Technical test", checked=True, basis=routing.basis(e)) | options
    return change(st, e, "startFlow", **claim)


async def reference(st, q, label, **opts):
    f = st.root / "assets" / (label + ".mkv")
    make_source(f, opts.pop("voice", None))
    e = media(st, f, "automated")
    e = change(
        st,
        e,
        "delivery",
        goal=opts.get("goal", "picture"),
        audioTag=opts.get("tag", "und"),
        styled=False,
    )
    rejects(Problem, enable, st, e)
    e = await checked(st, q, e, "probe")
    e = change(st, e, "confirm", confirmed=True, fields="progressive")
    e = await checked(st, q, e, "conform")
    e = change(st, e, "recipe", treatment=opts.get("model", "scale"), size=0)
    return e


def current(st, e):
    return [
        row["kind"]
        for row in st.sql(
            "SELECT kind FROM jobs WHERE episode=? AND state='done' ORDER BY rowid",
            e["id"],
        )
    ]


async def round_trip(root, config=None):
    root.mkdir(parents=True)
    st = Store(root, config)
    q = Runner(st, {"providers": config or {}})
    q.start()
    proof = {}
    try:
        e = await start(st, q, "manual")
        rejects(Problem, enable, st, e)
        e = await english(st, q, e, proof)
        e = await perform(st, q, e, proof, False)
        e = await finish_mix(st, q, e, proof)
        e = change(st, e, "delivery", goal="dub", audioTag="yue", styled=True)
        e = await checked(st, q, e, "master")
        r = st.results(e)["master"]
        read_all(st, e, root / "editions" / e["versions"]["master"], r)
        assert len(r["tracks"]) == 5 and r["technicalOnly"]
        e = sign_release(st, e)
        primary = e
        proof["manual"] = dict(
            jobs=current(st, e),
            decision=e["signatures"]["release"],
            clock=r["clock"],
            tracks=r["tracks"],
        )
        a = await reference(st, q, "one")
        b = await reference(st, q, "two", goal="english")
        older = dict(a, draft=dict(a["draft"], goal=None))
        proposed = dict(older, draft=dict(older["draft"], cues=[{"en": "Test"}]))
        assert routing.basis(older) != routing.basis(proposed)
        proof["legacyGoalInvalidates"] = True
        rejects(Problem, enable, st, a, checked=False)
        rejects(Problem, enable, st, a, basis="stale")
        if not config:
            rejects(Problem, enable, st, b, speech="yue")
        st.pause(True)
        a = enable(st, a)
        b = enable(st, b)
        q.notify()
        await asyncio.sleep(0.1)
        assert not st.sql("SELECT id FROM jobs WHERE state='queued'").fetchone()
        st.pause(False)
        routing.advance(st)
        jobs = st.sql(
            "SELECT id,episode FROM jobs WHERE state='queued' ORDER BY rowid"
        ).fetchall()
        assert len(jobs) == 2 and jobs[0]["episode"] == a["id"]
        st.cancel(jobs[0]["id"])
        assert st.job(jobs[0]["id"])["detail"].startswith("Cancelled before")
        assert routing.status(st, a["id"])["blocked"]
        b = await version(st, q, b, "sample")
        assert not b["signatures"].get("sample")
        assert "sample" not in st.get(a["id"])["versions"]
        b = accept(st, b, "sample")
        b = await version(st, q, b, "render")
        b = accept(st, b, "picture")
        routing.advance(st)
        assert (
            routing.status(st, b["id"])["panel"] == "english"
            and "master" not in b["versions"]
        )
        b = change(
            st,
            b,
            "cues",
            cues=[{"in": 402, "out": 2303, "en": "At the bridge.", "speaker": "Scout"}],
        )
        b = await version(st, q, b, "language")
        assert "master" not in b["versions"] and not b["signatures"].get("language")
        b = change(st, b, "signLanguage", **signature(b))
        b = await version(st, q, b, "master")
        assert not b["signatures"].get("release")
        b = sign_release(st, b)
        routing.advance(st)
        assert routing.status(st, b["id"])["state"] == "complete"
        proof["independentEpisode"] = dict(
            stoppedAt=["sample", "picture", "language", "release"],
            jobs=current(st, b),
            cancelWasIsolated=True,
        )
        # Simulate two positive, temporary OS file-busy reports without touching the originals.
        a = change(st, a, "resumeFlow")
        first = st.claim()
        assert first["episode"] == a["id"] and not first["previous"]
        st.finish(first, "failed", "Temporary sharing violation", transient=True)
        retry = st.claim()
        assert retry["previous"] == first["id"]
        st.finish(retry, "failed", "Temporary sharing violation", transient=True)
        assert st.claim() is None and routing.status(st, a["id"])["blocked"]
        a = change(st, a, "resumeFlow")
        q.notify()
        await reach(
            st,
            q,
            a["id"],
            lambda ep: q.process is not None and q.process.returncode is None,
            "start live cancel",
        )
        await q.close()
        assert st.paused() and routing.status(st, a["id"])["blocked"]
        st.close()
        st = Store(root, config)
        q = Runner(st, {"providers": config or {}})
        q.start()
        st.pause(False)
        q.notify()
        await asyncio.sleep(0.15)
        assert "sample" not in st.get(a["id"])["versions"]
        a = change(st, st.get(a["id"]), "resumeFlow")
        a = await version(st, q, a, "sample")
        a = accept(st, a, "sample")
        a = await version(st, q, a, "render")
        a = accept(st, a, "picture")
        a = await version(st, q, a, "master")
        assert st.results(a)["master"]["subtitles"] == 0
        proof["interrupted"] = dict(
            jobs=current(st, a),
            positiveBusyRetries=1,
            requiredResume=True,
            clock=st.results(a)["master"]["clock"],
        )
        a = change(st, a, "mode", mode="manual")
        assert (
            "routing" not in a and not a["signatures"] and "master" not in a["versions"]
        )
        # Reject bad per-row text without discarding unrelated valid proposals.
        raw = [
            dict(en="Unchanged", **{"in": 600, "out": 1500}),
            dict(en="", **{"in": 2000, "out": 3200}),
        ]
        out, issues = language.proposals(raw, ["<b>bad</b>", "Ready."])
        assert [x["en"] for x in out] == ["Unchanged", "Ready."] and len(issues) == 1
        proof["partialDraftHandled"] = True
        st.pause(True)
        await q.close()
        archive = root.parent / "backup.zip"
        snap = backup.create(root, root / "inbox", archive)
        # Only proved, reproducible segments may be removed. Changed lists and
        # unrecognized files preserve the complete cache. Older editions matter too.
        plan = reuse.trim(root)
        assert plan["count"] > 0
        rejects(Problem, reuse.trim, root, "0" * 64)
        segment = next((root / "shots").glob("*/*/shot.h264"))
        marker = segment.parent / "unrecognized.fixture"
        marker.write_bytes(b"test")
        rejects(Problem, reuse.trim, root, plan["basis"])
        assert marker.read_bytes() == b"test" and segment.is_file()
        assert backup.check_contents(root) == dict(episodes=3, approved=2)
        proof["storage"] = dict(deniedChanged=True, unknownPreserved=True, **plan)
        restored = root.parent / "recovered"
        rejects(Problem, backup.restore, archive, restored, "0" * 64)
        assert not restored.exists()
        check = backup.restore(archive, restored, snap["sha256"])
        rejects(Problem, backup.restore, archive, restored, snap["sha256"])
        assert check == dict(episodes=3, approved=2)
        recovered = Store(restored)
        try:
            copy = recovered.get(primary["id"])
            assert master_digest(copy) == primary["signatures"]["release"]["digest"]
            extract = restored / "editions" / copy["versions"]["master"]
            read_all(recovered, copy, extract, recovered.results(copy)["master"])
            assert recovered.paused()
            updated = change(recovered, copy, "levels", bedGain=-8, dialogueGain=0)
            assert (
                not updated["signatures"].get("release")
                and "master" not in updated["versions"]
            )
            rejects(Problem, recovered.enqueue, updated["id"], updated["rev"], "master")
            assert (
                digest(extract / "master.mkv") == copy["signatures"]["release"]["file"]
            )
        finally:
            recovered.close()
        history = next((restored / "editions").glob("*/result.json"))
        original = history.read_bytes()
        try:
            history.write_bytes(original + b" ")
            rejects(Problem, backup.check_contents, restored)
            rejects(
                Problem,
                backup.create,
                restored,
                restored / "inbox",
                root.parent / "broken.zip",
            )
            assert not (root.parent / "broken.zip").exists()
        finally:
            history.write_bytes(original)
        proof["changedHistoryDenied"] = True
        # Exercise an older release without the verification field on a disposable copy.
        import json
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(restored / "production.sqlite3")) as db:
            row = db.execute(
                "SELECT data FROM episodes WHERE id=?", (b["id"],)
            ).fetchone()[0]
            raw = json.loads(row)
            del raw["signatures"]["release"]["verification"]
            db.execute(
                "UPDATE episodes SET data=? WHERE id=?", (json.dumps(raw), b["id"])
            )
            db.commit()
        legacy = root.parent / "legacy.zip"
        old = backup.create(restored, restored / "inbox", legacy)
        legacy_target = root.parent / "old"
        assert backup.restore(legacy, legacy_target, old["sha256"]) == dict(
            episodes=3, approved=0
        )
        old_st = Store(legacy_target)
        try:
            restored_episode = old_st.get(b["id"])
            assert (
                "release" not in restored_episode["signatures"]
                and "master" in restored_episode["versions"]
            )
        finally:
            old_st.close()
        proof["legacySignatureCleared"] = True
        proof["backup"] = (
            snap
            | check
            | dict(
                coldReadback=True,
                rejectedExisting=True,
                wrongDigestRejected=True,
                mixInvalidatesMaster=True,
            )
        )
        print("Cold restore", check, "size", snap["size"], flush=True)
        return proof
    finally:
        if not q.task.done():
            await q.close()
        st.close()


async def assisted(root, config):
    """A deliberate operator-selected model stage, then a verified subtitled master."""
    root.mkdir(parents=True)
    st = Store(root, config)
    q = Runner(st, {"providers": config})
    q.start()
    proof = {}
    try:
        e = await start(st, q, "assisted")
        rejects(Problem, enable, st, e)
        e = await english(st, q, e, proof, True)
        assert (
            "routing" not in e
            and not st.sql("select 1 from jobs where state='queued'").fetchone()
        )
        e = change(st, e, "delivery", goal="english", audioTag="yue", styled=True)
        e = await checked(st, q, e, "master")
        r = st.results(e)["master"]
        read_all(st, e, root / "editions" / e["versions"]["master"], r)
        assert len(r["tracks"]) == 4 and not e["signatures"].get("release")
        e = sign_release(st, e)
        proof.update(
            jobs=current(st, e),
            tracks=r["tracks"],
            clock=r["clock"],
            modelAssistance="translation",
            release=e["signatures"]["release"],
        )
        print("AI-assisted", proof["jobs"], r["subtitles"], flush=True)
        return proof
    finally:
        await q.close()
        st.close()


async def run_ai(root, config):
    root.mkdir(parents=True)
    st = Store(root, config)
    q = Runner(st, {"providers": config})
    q.start()
    try:
        e = await reference(
            st,
            q,
            "test",
            goal="dub",
            tag="eng",
            voice=speech(config, root),
            model="animevideo",
        )
        e = enable(st, e, speech="en", translate=True, voice=True)
        e = await version(st, q, e, "sample")
        assert not e["signatures"]
        e = accept(st, e, "sample")
        e = await version(st, q, e, "render")
        e = accept(st, e, "picture")
        e = await version(st, q, e, "transcript")
        transcript = st.results(e)["transcript"]
        assert transcript["rows"] and not e["draft"]["cues"]
        e = change(
            st,
            e,
            "adopt",
            kind="transcript",
            job=e["versions"]["transcript"],
            checked=True,
        )
        # Exercise the handoff to local translation with actual invented source dialogue.
        e = change(
            st,
            e,
            "cues",
            cues=[
                dict(
                    source="師父，我們現在就走嗎？",
                    speaker="Scout",
                    **{"in": 400, "out": 4100},
                ),
                dict(
                    source="明天再走吧。", speaker="Scout", **{"in": 4600, "out": 8650}
                ),
            ],
        )
        e = await version(st, q, e, "translation")
        assert not e["draft"]["cues"][0]["en"]
        proposed = st.results(e)["translation"]
        e = change(
            st,
            e,
            "adopt",
            kind="translation",
            job=e["versions"]["translation"],
            checked=True,
        )
        routing.advance(st)
        assert (
            "language" not in e["versions"]
            and "uncertain" in routing.status(st, e["id"])["detail"]
        )
        e = change(
            st,
            e,
            "cues",
            cues=[
                row | {"uncertain": False, "en": msg}
                for row, msg in zip(
                    e["draft"]["cues"],
                    ["Master, shall we leave now?", "Let's leave tomorrow."],
                    strict=True,
                )
            ],
        )
        e = await version(st, q, e, "language")
        e = change(st, e, "signLanguage", **signature(e))
        e = change(st, e, "performer", **cast("stock"))
        routing.advance(st)
        assert (
            "take" not in e["versions"]
            and not st.sql("SELECT 1 FROM jobs WHERE kind='take'").fetchone()
        )
        e = change(st, e, "performer", automatic=True, **cast("stock"))
        e = await version(st, q, e, "take")
        routing.advance(st)
        assert not e["draft"]["selected"] and len(st.results(e)["take"]["takes"]) == 2
        assert not st.sql("SELECT 1 FROM jobs WHERE state='queued'").fetchone()
        result = dict(
            jobs=current(st, e),
            profileScope=e["draft"]["cast"]["Scout"]["scope"],
            asr=len(transcript["rows"]),
            translation=[x["en"] for x in proposed["rows"]],
            approvedBeforeSynthesis=True,
            automaticTakeSelection=False,
            technicalTest=True,
            models=list(e["draft"]["models"]),
            stopped=routing.status(st, e["id"])["detail"],
        )
        print(result, flush=True)
        return result
    finally:
        await q.close()
        st.close()


async def main(a):
    root = a.out.resolve()
    root.mkdir(parents=True)
    if a.providers:
        config = configured(a.providers)
        if a.assisted:
            proof = await assisted(root / "assisted", config)
        else:
            proof = await run_ai(root / "autovoice", config)
    else:
        proof = await round_trip(root / "workspace")
    record(root / "passed.json", proof)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--providers", type=Path)
    p.add_argument("--assisted", action="store_true")
    asyncio.run(main(p.parse_args()))
