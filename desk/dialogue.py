"""Language and voice dependency edges, explicit authorizations and view models."""

from __future__ import annotations
from . import language as english, casting as cast, continuity
from .core import fingerprint, number, require, require_file, safe, text

ACTIONS = (
    "openSrt",
    "embeddedText",
    "reviewNotes",
    "terms",
    "draft",
    "adopt",
    "signLanguage",
    "performer",
    "takeRequest",
    "selectTake",
    "reviewTake",
    "bed",
    "levels",
    "signMix",
    "originalOnly",
    "newLanguage",
)


def voice_effects(settings, cast_members):
    """Only store active, bounded controls for assigned characters."""
    require(type(settings) is dict, "Check character effects.")
    result = {}
    for name, values in settings.items():
        require(name in cast_members, "Choose a character in this cast.")
        require(
            type(values) is dict and values.keys() <= {"presence", "threshold", "deess", "noise"},
            "Check the EQ, compression, noise and de-essing controls.",
        )
        presence = number(values.get("presence", 0), -6, 6)
        threshold = number(values.get("threshold", 0), -36, 0)
        deess = number(values.get("deess", 0), 0, 100)
        noise = number(values.get("noise", 0), 0, 12)
        if presence or threshold or deess or noise:
            result[name] = dict(presence=presence, threshold=threshold, deess=deess)
            if noise:
                result[name]["noise"] = noise
    return result


def actions(st, ep, results, p, action):
    d = ep["draft"]
    require("conform" in results, "Choose a verified reference first.")
    if action == "reviewNotes":
        continuity.apply(st, ep, results, p)
        return
    if action == "embeddedText":
        from .srt import entries
        from .store import validate_cues

        ref = results["conform"]
        column = p.get("column")
        require(ref.get("embedded") and column in ("source","en") and p.get("replace") is True,
                "Confirm the embedded draft and wording.")
        job = ep["versions"]["conform"]
        path = safe(st.root, "editions", job, "embedded.srt", file=True)
        require_file(path, ref["files"]["embedded.srt"]["sha"])
        rows = [{"in":a,"out":b,column:line,"uncertain":True} for a,b,line in entries(path)]
        d.update(cues=validate_cues(rows,ref["clock"]["end"],ref["clock"]["lead"]),
                 imported=None, originDraft="embedded-"+job, transcriptUsed=None)
        st.invalidate(ep, "translation")
    elif action == "openSrt":
        a = st.data("assets", p.get("asset"))
        require(
            a["role"] == "english"
            and a["episode"] == ep["id"]
            and p.get("replace") is True,
            "Confirm the timed file and current episode.",
        )
        f = safe(st.root, "assets", a["file"], file=True)
        require_file(f, a["sha"])
        rows = english.parse_srt(f, results["conform"]["clock"])
        d.update(cues=rows, imported=a["id"], originDraft=a["id"])
        st.invalidate(ep, "translation")
    elif action == "terms":
        d["glossary"] = text(p.get("terms", ""), 2400, blank=True, lines=True)
        st.invalidate(ep, "translation")
    elif action == "draft":
        stage = english.request(st, ep, p)
        st.invalidate(ep, stage)
    elif action == "adopt":
        stage = english.adopt(st, ep, p, results)
        st.invalidate(ep, "translation" if stage == "transcript" else "language")
    elif action == "newLanguage":
        st.invalidate(ep, "language")
    elif action == "signLanguage":
        sig = english.sign(ep, results, p)
        st.invalidate(ep, "take")
        st.update(ep, "bilingual approval", sig)
        return
    elif action == "performer":
        member = cast.casting(st, ep, p)
        st.invalidate(ep, "take")
        st.update(ep, "casting", member)
        return
    elif action == "takeRequest":
        cast.prepare_take(st, ep, p)
        st.invalidate(ep, "take")
    elif action == "reviewTake":
        cast.review_take(st, ep, p)
        return
    elif action == "selectTake":
        cast.choose_take(st, ep, p)
        st.invalidate(ep, "mix")
    elif action == "bed":
        cast.assign_bed(st, ep, p)
        st.invalidate(ep, "mix")
    elif action == "levels":
        d["dialogueGain"] = number(p.get("dialogueGain", 0), -48, 12)
        d["bedGain"] = number(p.get("bedGain", -3), -48, 12)
        settings = p.get("bus", {})
        require(type(settings) is dict, "Check the bus settings.")
        target = settings.get("lufs", 0)
        require(type(target) is int and target in (0,-16,-23,-24), "Choose a loudness target.")
        effects = voice_effects(settings.get("effects", {}), d["cast"])
        d["bus"] = dict(
            duck=number(settings.get("duck", 0), 0, 18),
            stems=settings.get("stems") is True,
            lufs=target,
        )
        if effects:
            d["bus"]["effects"] = effects
        st.invalidate(ep, "mix")
    elif action == "signMix":
        sig = cast.sign(ep, results.get("mix"), p)
        d["goal"] = "dub"
        st.invalidate(ep, "master")
        st.update(ep, "performance and mix approval", sig)
        return
    elif action == "originalOnly":
        d["dub"] = False
        d["goal"] = "english"
        st.invalidate(ep, "master")
    st.update(ep, action, {"draft": fingerprint(d)})


def eligible(ep, kind):
    d = ep["draft"]
    require("conform" in ep["versions"], "Complete the reference first.")
    if kind in ("transcript", "translation"):
        provider = "whisper" if kind == "transcript" else "qwen"
        require(
            d["mode"] != "manual"
            and d["adapterIds"].get(provider)
            and not ep["signatures"].get("language"),
            "Confirm a new local draft request.",
        )
    elif kind == "language":
        require(
            "render" in ep["versions"] and d["cues"],
            "Render a picture and prepare English first.",
        )
    elif kind == "take":
        cast.work_ready(ep)
        require(d.get("takeRequest"), "Choose a cue and confirm this performer.")
    elif kind == "mix":
        cast.work_ready(ep)
        require(d["selected"], "Select a performance first.")
    elif kind == "master":
        from .master import verify_plan

        verify_plan(ep)


def view(st, ep, results):
    detail = results.get("conform")
    takes = []
    for row in st.sql(
        "SELECT id,result,kind,state FROM jobs WHERE episode=? AND kind='take' AND state='done' ORDER BY rowid DESC",
        ep["id"],
    ):
        takes.extend(t | {"job": row["id"]} for t in cast.take_rows(row))
    d = ep["draft"]
    basis = {r["id"]: cast.line_basis(ep, r) for r in cast.spoken(d)}
    for take in takes:
        recording = cast.recording_basis(
            d, {"id": take["cue"]}, take["job"], fallback=basis.get(take["cue"])
        )
        take["current"] = take["basis"] == recording and (
            d["mode"] != "manual" or take["kind"] == "recorded"
        )
    return dict(
        takes=takes,
        languageChecks=english.checks(d["cues"], detail["clock"]) if detail else [],
        choices=dict(languages=english.LANGUAGES, presets=cast.PRESETS),
        includeMix=cast.ready(ep) and d["dub"],
    )


def invalidate(ep, stage):
    d = ep["draft"]
    all_stages = {
        "probe",
        "conform",
        "sample",
        "render",
        "transcript",
        "translation",
        "language",
        "take",
        "mix",
        "master",
    }
    losses = {
        "probe": all_stages,
        "conform": all_stages - {"probe"},
        "sample": {"sample", "render", "language", "take", "mix", "master"},
        "render": {"render", "language", "take", "mix", "master"},
        "transcript": {
            "transcript",
            "translation",
            "language",
            "take",
            "mix",
            "master",
        },
        "translation": {"translation", "language", "take", "mix", "master"},
        "language": {"language", "take", "mix", "master"},
        "take": {"take", "mix", "master"},
        "mix": {"mix", "master"},
        "master": {"master"},
    }[stage]
    for key in losses:
        ep["versions"].pop(key, None)
        ep.get("inspections", {}).pop(key, None)
    if not ep.get("inspections"):
        ep.pop("inspections", None)
    for key, decision in (
        ("sample", "sample"),
        ("render", "picture"),
        ("language", "language"),
        ("mix", "mix"),
        ("master", "release"),
    ):
        if key in losses:
            ep["signatures"].pop(decision, None)
    if "language" in losses:
        if stage != "language":
            d.pop("pendingTiming", None)
        d["languageOK"] = False
        cast.reset(d)
    if "mix" in losses:
        d["dub"] = False
    if "conform" in losses:
        d.pop("captions", None)
        ep["signatures"].pop("captions", None)
        d.pop("takeReviews", None)
        d.pop("bus", None)
        d.update(cast.defaults())
        d.update(cues=[], imported=None, originDraft="manual", transcriptUsed=None)
