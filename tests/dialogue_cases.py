"""Local English, recording, cast and mix acceptance using invented dialogue and test signals.

Supply --providers only for an on-device technical run. No microphone or existing work is opened.
"""

from __future__ import annotations
import argparse
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import time
import wave

from desk.core import APP, Problem, code, digest, record
from desk.media import ff, decoded_hash
from desk.providers import configured, environment
from desk.runner import Runner
from desk.store import Store
from desk.sound import read24
from desk_proofs import rejects
from desk_regression import change, checked, accept


def attach(st, e, role, path):
    return st.asset(
        e["id"],
        e["rev"],
        dict(
            id=code(),
            episode=e["id"],
            role=role,
            file=path.name,
            name=path.name,
            size=path.stat().st_size,
            sha=digest(path),
        ),
    )


def newest(st, e, role):
    return next(v["id"] for v in st.view(e["id"])["assets"] if v["role"] == role)


def signature(e):
    return dict(
        job=e["versions"]["language"],
        checked=True,
        name="Test reader",
        note="Invented fixture only. No program approval.",
    )


def cast(kind, scope="review"):
    return dict(
        kind=kind,
        character="Scout",
        credit="Fixture",
        pronunciation="Scout",
        permission="Technical synthetic test only",
        reviewer="Fixture",
        scope=scope,
        permitted=True,
        preset="af_heart",
        pace=100,
    )


def select(st, e, t, **extra):
    p = dict(cue=t["cue"], job=t["job"], reviewer="Test playback", heard=True, gain=-6)
    p.update({k: t["suggestion"][k] for k in ("trim", "tail", "offset")})
    return change(st, e, "selectTake", **(p | extra))


def guard(st, e, kind):
    rejects(Problem, st.enqueue, e["id"], e["rev"], kind)


def guide(store, e):
    return store.view(e["id"])["takes"][0]


def speech(config, base):
    tts = config["kokoro"]
    sample = "This is a local timing test. The next scene begins after the bridge."
    request = base / "read.json"
    record(request, [dict(preset="af_heart", line=sample, pace=1)])
    args = [
        tts["executable"],
        "-I",
        "-B",
        APP / "desk/speak_local.py",
        tts["files"]["weight"]["path"],
        tts["files"]["bank"]["path"],
        request,
    ]
    subprocess.run(args, env=environment(), timeout=120, check=True)
    return base / "voice-0.wav"


def make_source(path, voice=None):
    sound = (
        ["-i", voice]
        if voice
        else ["-f", "lavfi", "-i", "sine=frequency=550:sample_rate=48000:duration=9"]
    )
    ff(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=160x120:r=25:d=9"
        if os.environ.get("STUDIO_COMPACT_TESTS")
        else "testsrc2=s=320x240:r=25:d=9",
        *sound,
        "-af",
        "aresample=48000,apad=whole_len=432000,atrim=end_sample=432000",
        "-output_ts_offset",
        "0.2",
        "-c:v",
        "ffv1",
        "-c:a",
        "pcm_s16le",
        path,
    )


async def start(st, q, mode, voice=None):
    path = st.root / "assets" / "first.mkv"
    make_source(path, voice)
    project = st.project(dict(name="The old bridge", mode=mode, language="Cantonese"))
    e = st.episode(project["id"], dict(name="At the river"))
    e = attach(st, e, "source", path)
    e = await checked(st, q, e, "probe")
    e = change(st, e, "confirm", confirmed=True, fields="progressive")
    e = await checked(st, q, e, "conform")
    e = change(st, e, "recipe", treatment="scale", size=0)
    e = await checked(st, q, e, "sample")
    e = accept(st, e, "sample")
    e = await checked(st, q, e, "render")
    return accept(st, e, "picture")


async def english(st, q, e, proof, use_models=False):
    path = st.root / "assets" / "pilot.srt"
    path.write_bytes(
        b"\xef\xbb\xbf1\r\n00:00:00,400 --> 00:00:03,900\r\nAre we leaving now?\r\n\r\n2\r\n00:00:04,200 --> 00:00:08,500\r\nTomorrow.\r\n"
    )
    initial = digest(path)
    e = attach(st, e, "english", path)
    key = newest(st, e, "english")
    rejects(Problem, change, st, e, "openSrt", asset=key)
    e = change(st, e, "openSrt", asset=key, replace=True)
    guard(st, e, "master")
    rows = e["draft"]["cues"]
    assert len(rows) == 2 and rows[0]["in"] == 400
    e = change(st, e, "terms", terms="師父 = Master\nScout = messenger")
    rows[0].update(
        source="師父，我們現在就走嗎？", meaning="Asking the teacher", uncertain=True
    )
    rows[1].update(source="明天再走吧。")
    e = change(st, e, "cues", cues=rows)
    if use_models:
        e = change(st, e, "draft", kind="translation")
        then = time.monotonic()
        e = await checked(st, q, e, "translation")
        task = e["versions"]["translation"]
        proposal = st.results(e)["translation"]
        assert proposal["source"] and all(row["uncertain"] for row in proposal["rows"])
        assert e["draft"]["cues"] == rows
        proof["translation"] = dict(
            seconds=round(time.monotonic() - then, 2),
            provider=proposal["provider"],
            english=[r["en"] for r in proposal["rows"]],
        )
        rejects(Problem, change, st, e, "adopt", kind="translation", job=task)
        e = change(st, e, "adopt", kind="translation", job=task, checked=True)
        assert all(
            r["source"] == p["source"]
            for r, p in zip(e["draft"]["cues"], rows, strict=True)
        )
    else:
        rejects(Problem, change, st, e, "draft", kind="translation")
    e = await checked(st, q, e, "language")
    rejects(Problem, change, st, e, "signLanguage", **signature(e))
    proof["unresolvedStopped"] = True
    e = change(
        st,
        e,
        "cues",
        cues=[
            r
            | dict(
                en=line, uncertain=False, speaker="Scout", direction="Quietly", dub=line
            )
            for r, line in zip(
                rows,
                ["Master, are we leaving now?", "Let's leave tomorrow."],
                strict=True,
            )
        ],
    )
    guard(st, e, "master")
    e = await checked(st, q, e, "language")
    edition = st.root / "editions" / e["versions"]["language"]
    assert "Master, are we leaving now?" in (edition / "english.ass").read_text("utf8")
    assert "師父" not in (edition / "english.srt").read_text("utf8")
    assert digest(path) == initial
    assert (edition / "review.mp4").is_file()
    e = change(st, e, "signLanguage", **signature(e))
    proof["import"] = dict(
        initial=initial,
        changed=digest(edition / "english.srt"),
        ass=digest(edition / "english.ass"),
        rows=2,
        clock=st.results(e)["conform"]["clock"]["end"],
    )
    return e


async def perform(st, q, e, proof, use_models):
    ids = [r["id"] for r in e["draft"]["cues"]]
    private = cast("stock" if use_models else "actor")
    rejects(Problem, change, st, e, "performer", **(private | dict(permitted=False)))
    if not use_models:
        rejects(Problem, change, st, e, "performer", **cast("stock"))
    e = change(st, e, "performer", **private)
    asset = None
    if not use_models:
        take = st.root / "assets" / "session.wav"
        ff(
            "-f",
            "lavfi",
            "-i",
            "sine=f=631:r=44100:d=1.7",
            "-af",
            "adelay=197:all=1,apad=pad_dur=0.15",
            "-c:a",
            "pcm_s16le",
            take,
        )
        e = attach(st, e, "take", take)
        asset = newest(st, e, "take")
        proof["original"] = digest(take)

    def batch(ep, i=0):
        return dict(
            kind="generated" if use_models else "recorded",
            cue=ids[i],
            character="Scout",
            session="Fixture one",
            asset=asset,
            authorized=True,
            all=use_models,
        )

    if use_models:
        rejects(
            Problem, change, st, e, "takeRequest", **(batch(e) | dict(authorized=False))
        )
    e = change(st, e, "takeRequest", **batch(e))
    then = time.monotonic()
    e = await checked(st, q, e, "take")
    first = guide(st, e)
    assert first["current"] and first["samples"] > 12000 and not first["clipped"]
    proof["take"] = dict(
        scope=first["profile"]["scope"],
        kind=first["kind"],
        samples=first["samples"],
        seconds=round(time.monotonic() - then, 2),
        suggestion=first["suggestion"],
        count=len(st.results(e)["take"]["takes"]),
    )
    rejects(Problem, select, st, e, first, heard=False)
    rejects(Problem, select, st, e, first, offset=-1000)
    e = select(st, e, first, offset=3000)
    e = await checked(st, q, e, "mix")
    m = st.results(e)["mix"]
    reasons = {r["reason"] for r in m["issues"]}
    assert (
        not m["complete"]
        and m["dialogueOnly"]
        and m["missing"]
        and {"Overrun", "Check cast permission"} <= reasons
    )
    rejects(
        Problem,
        change,
        st,
        e,
        "signMix",
        job=e["versions"]["mix"],
        heard=True,
        synced=True,
    )
    proof["stops"] = sorted(reasons) + [
        "Missing recording",
        "No music bed",
        "Consent required",
    ]
    if use_models:
        # No studio or synthetic voice is certified for release in the provider exercise.
        manual = change(st, e, "mode", mode="manual")
        assert (
            not manual["draft"]["cast"]
            and not manual["draft"]["selected"]
            and not manual["draft"]["adapterIds"]
        )
        assert (
            "translation" not in manual["versions"] and "mix" not in manual["versions"]
        )
        guard(st, manual, "take")
        return manual
    e = change(st, e, "performer", **cast("actor", "release"))
    assert not e["draft"]["selected"]
    rejects(Problem, select, st, e, first)
    for i in range(len(ids)):
        e = change(st, e, "takeRequest", **batch(e, i))
        e = await checked(st, q, e, "take")
        t = guide(st, e)
        assert t["original"] == proof["original"] and t["cue"] == ids[i]
        if i == 0:
            import numpy as np
            second = st.root / "assets" / "pickup.wav"
            ff("-f","lavfi","-i","sine=f=850:r=48000:d=1.4","-c:a","pcm_s24le",second)
            e = attach(st,e,"take",second)
            pickup = newest(st,e,"take")
            e = change(st,e,"takeRequest",**(batch(e)|dict(asset=pickup,session="Pickup")))
            e = await checked(st,q,e,"take")
            insert = guide(st,e)
            plan = dict(base=t["job"],insert=insert["job"],start=21001,end=35003,offset=123,fade=241)
            request = batch(e)|dict(comp=plan,session="Combined")
            for bad in [dict(base=insert["job"]),dict(offset=90000),dict(fade=7002)]:
                rejects(Problem,change,st,e,"takeRequest",**(request|dict(comp=plan|bad)))
            e = change(st,e,"takeRequest",**request)
            e = await checked(st,q,e,"take")
            combined = guide(st,e)
            def samples(row):
                path = st.root / "editions" / row["job"] / row["file"]
                assert digest(path)==row["sha"]
                with wave.open(str(path),"rb") as stream:
                    return read24(stream,stream.getnframes()).astype(float)
            old,part,new = map(samples,(t,insert,combined))
            assert len(old)==len(new) and np.array_equal(old[:21001],new[:21001])
            assert np.array_equal(old[35003:],new[35003:])
            assert np.array_equal(new[21242:34762],part[364:13884])
            ramp = np.arange(1,242)[:,None]/242
            for start,offset,weight in [(21001,123,ramp),(34762,13884,1-ramp)]:
                wanted = old[start:start+241]*(1-weight)+part[offset:offset+241]*weight
                assert np.max(np.abs(wanted-new[start:start+241]))<=1/8388608
            proof["comp"] = dict(samples=len(new),inserted=14002,fade=241)
            t = combined
        e = select(st, e, t)
        if i == 0:
            from desk.casting import selected_pickup
            parents = e["draft"]["selected"][ids[i]]["parents"]
            assert parents == [plan["base"],plan["insert"]]
            fields = dict(job=parents[1],cue=ids[i],comment="Review pickup",reviewer="Fixture director")
            e = change(st,e,"reviewTake",**fields,pickup=True)
            assert selected_pickup(e["draft"])
            rejects(Problem, select, st, e, t)
            e = change(st,e,"reviewTake",**fields,pickup=False)
            assert not selected_pickup(e["draft"])
    assert digest(take) == proof["original"]
    return e


async def finish_mix(st, q, e, proof):
    fx = st.root / "assets" / "bed.wav"
    ff(
        "-f",
        "lavfi",
        "-i",
        "sine=f=223:r=48000:d=9.2",
        "-af",
        "volume=0.1",
        "-ac",
        2,
        "-c:a",
        "pcm_s24le",
        fx,
    )
    e = attach(st, e, "effects", fx)
    bed = dict(
        asset=newest(st, e, "effects"),
        permission="Synthetic sine generated here",
        reviewer="Fixture",
    )
    rejects(Problem, change, st, e, "bed", **bed)
    e = change(st, e, "bed", **bed, checked=True)
    effects = {next(iter(e["draft"]["cast"])): {"presence": 1, "threshold": -18, "deess": 25}}
    e = change(st, e, "levels", bedGain=-3, dialogueGain=0,
               bus={"stems": True, "duck": 4, "effects": effects})
    assert e["draft"]["bus"]["effects"] == effects
    e = await checked(st, q, e, "mix")
    z = st.results(e)["mix"]
    assert z["complete"] and z["samples"] == 441600 and z["placed"] == 2, z
    folder = st.root / "editions" / e["versions"]["mix"]
    assert decoded_hash(["-i", fx], 0) == decoded_hash(
        ["-i", folder / "effects.wav"], 0
    )
    assert (folder / "performance.mp4").is_file()
    with wave.open(str(folder / "dialogue.wav"), "rb") as w:
        assert w.getnframes() == 441600 and w.getsampwidth() == 3
        data = read24(w, 441600)[:, 0]
    import numpy as np

    assert z["characterStems"] and z["stereoCorrelation"] > 0.99
    combined = np.zeros_like(data)
    for name in z["characterStems"].values():
        with wave.open(str(folder/name),"rb") as stem:
            assert stem.getnframes() == 441600
            combined += read24(stem,441600)[:,0]
    assert np.allclose(combined,data,atol=2e-7)
    markers = []
    for row in e["draft"]["cues"]:
        placement = e["draft"]["selected"][row["id"]]
        base = placement["start"]
        samples = placement["samples"]
        assert (
            not data[base - 40 : base].any()
            and not data[base + samples : base + samples + 40].any()
        )
        assert abs(data[base : base + samples]).max() > 0.01
        markers.append([base, base + samples])
    sig = dict(
        job=e["versions"]["mix"],
        director="Fixture",
        mixer="Fixture",
        listening="Technical signal only",
        heard=True,
    )
    rejects(Problem, change, st, e, "signMix", **sig)
    e = change(st, e, "signMix", **sig, synced=True)
    assert st.view(e["id"])["includeMix"]
    proof["complete"] = dict(
        samples=z["samples"],
        meter=z["meter"],
        placements=markers,
        stem=decoded_hash(["-i", folder / "english-mix.wav"], 0),
    )
    return e


async def exercise(base, mode="manual", config=None):
    base.mkdir(parents=True)
    st = Store(base, config)
    q = Runner(st, {"providers": config or {}})
    q.start()
    proof = {"mode": mode}
    try:
        local = bool(config)
        e = await start(st, q, mode, speech(config, base) if local else None)
        if local:
            e = change(st, e, "draft", kind="transcript", language="en")
            before = time.monotonic()
            e = await checked(st, q, e, "transcript")
            r = st.results(e)["transcript"]
            assert not e["draft"]["cues"] and r["rows"]
            e = change(
                st,
                e,
                "adopt",
                kind="transcript",
                job=e["versions"]["transcript"],
                checked=True,
            )
            text = " ".join(v["source"] for v in e["draft"]["cues"])
            assert "timing" in text.lower() and all(
                x["uncertain"] for x in e["draft"]["cues"]
            )
            proof["transcription"] = dict(
                words=text,
                seconds=round(time.monotonic() - before, 2),
                provider=r["provider"],
            )
        else:
            rejects(Problem, change, st, e, "draft", kind="transcript", language="yue")
        e = await english(st, q, e, proof, local)
        e = await perform(st, q, e, proof, local)
        if not local:
            e = await finish_mix(st, q, e, proof)
            e = change(st, e, "levels", bedGain=-5, dialogueGain=-3)
            assert not e["draft"]["dub"] and "mix" not in e["signatures"]
            e = change(st, e, "cues", cues=e["draft"]["cues"][:1])
            assert not e["draft"]["selected"] and not e["draft"]["languageOK"]
            assert not set(("language", "take", "mix", "master")) & e["versions"].keys()
            guard(st, e, "master")
            assert (
                not set(("torch", "onnxruntime", "transformers", "kokoro_onnx"))
                & sys.modules.keys()
            )
        proof["invalidated"] = True
        record(base / "passed.json", proof)
        print(
            mode,
            proof["take"],
            proof.get("complete", "Technical review only"),
            flush=True,
        )
        return proof
    finally:
        await q.close()
        st.close()


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out", required=True, type=Path)
    a.add_argument("--providers", type=Path)
    p = a.parse_args()
    asyncio.run(
        exercise(
            p.out.resolve(),
            "assisted" if p.providers else "manual",
            configured(p.providers),
        )
    )
