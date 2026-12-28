"""Episode cast, scoped permissions and deliberate performance choices."""

from __future__ import annotations
import json
from .core import fingerprint, mix_samples, ident, now, number, one, require, text
from .language import approved
from .local_models import choose, PRESETS
from .treatments import signed as picture_signed


def defaults():
    return dict(
        cast={},
        selected={},
        takeRequest=None,
        bed=None,
        bedGain=-3,
        dialogueGain=0,
        dub=False,
    )


def spoken(d):
    return [r for r in d["cues"] if r["kind"] in ("dialogue", "narration")]


def getcue(d, uid):
    item = next((r for r in spoken(d) if r["id"] == ident(uid)), None)
    require(item, "Select an active dialogue or narration cue.")
    return item


def work_ready(ep):
    require(
        picture_signed(ep, "picture") and approved(ep),
        "Approve the picture and bilingual dialogue first.",
    )


def casting(st, ep, p):
    work_ready(ep)
    d = ep["draft"]
    character = text(p.get("character"), 72)
    require(
        any(r["speaker"] == character for r in spoken(d)),
        "Select an assigned character from this dialogue edition.",
    )
    require(
        p.get("permitted") is True,
        "Verify the performer or stock-voice permission first.",
    )
    kind = one(p.get("kind"), ("actor", "stock"))
    member = dict(
        kind=kind,
        character=character,
        credit=text(p.get("credit"), 100),
        pronunciation=text(p.get("pronunciation", ""), 200, blank=True),
        permission=text(p.get("permission"), 320),
        reviewer=text(p.get("reviewer"), 72),
        scope=one(p.get("scope"), ("review", "release")),
        at=now(),
    )
    if kind == "stock":
        member.update(
            preset=one(p.get("preset"), PRESETS),
            provider=choose(st, d, "kokoro"),
            pace=number(p.get("pace", 100), 80, 120),
        )
    if p.get("automatic") is True:
        plan = ep.get("routing")
        require(
            kind == "stock"
            and plan
            and plan["voice"]
            and plan["providers"]["kokoro"] == member.get("provider"),
            "Approve a local voice plan first.",
        )
        member.update(
            automaticEdition=ep["versions"]["language"], automaticPlan=plan["id"]
        )
    d["cast"][character] = member
    for row in spoken(d):
        if row["speaker"] == character:
            d["selected"].pop(row["id"], None)
    d["takeRequest"] = None
    return member


def assign_bed(st, ep, p):
    work_ready(ep)
    d = ep["draft"]
    key = p.get("asset")
    if not key:
        d["bed"] = None
        d["dub"] = False
        return
    asset = st.data("assets", key)
    require(
        asset["role"] == "effects" and asset["episode"] == ep["id"],
        "Choose the approved music and effects stem.",
    )
    require(
        p.get("checked") is True,
        "Confirm a licensed, dialogue-free music and effects stem on the full program clock.",
    )
    d["bed"] = dict(
        asset=key,
        sha=asset["sha"],
        scope=text(p.get("permission"), 320),
        reviewer=text(p.get("reviewer"), 72),
        when=now(),
    )


def line_basis(ep, row):
    return fingerprint(
        {
            "cue": row,
            "member": ep["draft"]["cast"].get(row["speaker"]),
            "edition": ep["versions"].get("language"),
            "picture": ep["versions"].get("render"),
            "reference": ep["versions"].get("conform"),
        }
    )


def comp_plan(st, ep, row, settings):
    require(type(settings) is dict, "Choose two actor takes.")
    sources = []
    for key in ("base", "insert"):
        job = ident(settings.get(key))
        take, _ = current_take(st, ep, row, job)
        require(take["kind"] == "recorded" and not take.get("comp")
                and not take.get("clipped") and not pickup_requested(ep["draft"],row["id"],job),
                "Choose two current, unclipped actor recordings without a pickup hold.")
        sources.append(dict(job=job, file=take["file"], sha=take["sha"],
                            source=take["source"], samples=take["samples"]))
    base, insert = sources
    require(base["job"] != insert["job"] and base["source"] != insert["source"],
            "Choose a different recording for the pickup.")
    start = number(settings.get("start"),0,base["samples"]-1)
    end = number(settings.get("end"),start+1,base["samples"])
    offset = number(settings.get("offset"),0,insert["samples"]-(end-start))
    fade = number(settings.get("fade"),0,(end-start)//2)
    return dict(base=base["job"],insert=insert["job"],start=start,end=end,offset=offset,fade=fade,sources=sources)


def prepare_take(st, ep, p):
    work_ready(ep)
    d = ep["draft"]
    kind = one(p.get("kind"), ("recorded", "generated"))
    character = text(p.get("character"), 72)
    member = d["cast"].get(character)
    require(
        member and member["permission"], "Register the performer and permission first."
    )
    request = dict(
        kind=kind,
        character=character,
        lines=[],
        session=text(p.get("session"), 96),
        at=now(),
    )
    if p.get("comp") is not None:
        require(kind == "recorded" and member["kind"]=="actor", "Combine actor recordings only.")
        rows = [getcue(d, p.get("cue"))]
        request["comp"] = comp_plan(st,ep,rows[0],p["comp"])
    elif kind == "generated":
        require(
            member["kind"] == "stock" and p.get("authorized") is True,
            "Confirm the permission for this stock voice and performance.",
        )
        require(
            choose(st, d, "kokoro") == member["provider"],
            "The voice bank changed. Reconfirm the profile.",
        )
        if p.get("all") is True:
            rows = [
                row
                for row in spoken(d)
                if row["speaker"] == character and row["id"] not in d["selected"]
            ]
            if p.get("missingOnly") is True:
                current = {r["id"]: line_basis(ep, r) for r in rows}
                for job in st.sql(
                    "SELECT kind,state,result FROM jobs WHERE episode=? AND kind='take' AND state='done'",
                    ep["id"],
                ):
                    for t in take_rows(job):
                        if current.get(t["cue"]) == t["basis"]:
                            current.pop(t["cue"])
                rows = [r for r in rows if r["id"] in current][:100]
        else:
            rows = [getcue(d, p.get("cue"))]
    else:
        require(
            member["kind"] == "actor",
            "Select a cleared studio performer for an actor take.",
        )
        rows = [getcue(d, p.get("cue"))]
        asset = st.data("assets", p.get("asset"))
        require(
            asset["episode"] == ep["id"] and asset["role"] == "take",
            "Choose a recording from this episode.",
        )
        request["asset"] = asset["id"]
    require(
        1 <= len(rows) <= 800,
        "Choose a character with 1–800 pending lines or work cue by cue.",
    )
    for r in rows:
        require(
            r["speaker"] == character,
            "Match the performer to the speaker of the selected cue.",
        )
        request["lines"].append(dict(cue=r["id"], basis=line_basis(ep, r)))
    d["takeRequest"] = request


def take_rows(job):
    if job["state"] != "done" or job["kind"] != "take":
        return []
    return json.loads(job["result"])["takes"]


def fit_ms(start, samples, out_ms):
    """Any positive sample overrun needs review, even below half a millisecond."""
    return (start + samples + 47) // 48 - out_ms


def recording_basis(d, row, job, *, fallback):
    """A retime can carry only its explicitly selected take across editions."""
    chosen = d["selected"].get(row["id"])
    if chosen and chosen["job"] == job and chosen["basis"] == fallback:
        return chosen.get("recordingBasis", fallback)
    return fallback


def current_take(st, ep, row, job):
    d = ep["draft"]
    tjob = st.job(job)
    require(tjob["episode"] == ep["id"], "Choose a take from this episode.")
    take = next((v for v in take_rows(tjob) if v["cue"] == row["id"]), None)
    basis = line_basis(ep, row)
    require(
        take and take["basis"] == recording_basis(d, row, job, fallback=basis),
        "This line, profile or edition changed. Use a matching take.",
    )
    require(
        take["kind"] == "recorded" or d["mode"] != "manual",
        "Choose a human recording in Manual mode.",
    )
    return take, basis


def pickup_requested(d, cue, job):
    return d.get("takeReviews", {}).get(cue, {}).get(job, {}).get("pickup", False)


def selected_pickup(d):
    return any(
        pickup_requested(d,cue,job)
        for cue,s in d["selected"].items()
        for job in (s["job"], *s.get("parents",[]))
    )


def review_take(st, ep, p):
    """Rate one job/cue pair. A held selection remains available for comparison."""
    work_ready(ep)
    d = ep["draft"]
    row = getcue(d, p.get("cue"))
    cue = row["id"]
    job = ident(p.get("job"))
    current_take(st, ep, row, job)
    rating = number(p.get("rating", 0), 0, 5)
    note = text(p.get("comment", ""), 480, blank=True, lines=True)
    pickup = p.get("pickup")
    require(type(pickup) is bool, "Confirm whether a pickup is needed.")
    require(not pickup or note, "Describe what to change in the pickup.")
    reviewer = text(p.get("reviewer"), 72)
    changed = pickup_requested(d, cue, job) != pickup
    reviews = d.setdefault("takeReviews", {})
    by_job = reviews.setdefault(cue, {})
    if rating or note or pickup:
        by_job[job] = dict(
            rating=rating, comment=note, pickup=pickup, reviewer=reviewer, at=now()
        )
    else:
        require(job in by_job, "Give the take a rating or add a comment.")
        del by_job[job]
        if not by_job:
            del reviews[cue]
        if not reviews:
            del d["takeReviews"]
    chosen = d["selected"].get(cue, {})
    selected = chosen.get("job") == job or job in chosen.get("parents",[])
    st.invalidate(ep, "mix" if changed and selected else "master")
    st.update(ep, "take review", dict(
        cue=cue, job=job, reviewer=reviewer, rating=rating, pickup=pickup,
        review=fingerprint(by_job.get(job)),
    ))


def choose_take(st, ep, p):
    work_ready(ep)
    d = ep["draft"]
    row = getcue(d, p.get("cue"))
    if p.get("clear") is True:
        d["selected"].pop(row["id"], None)
        return
    job = ident(p.get("job"))
    take, basis = current_take(st, ep, row, job)
    require(
        not pickup_requested(d, row["id"], job) and not any(
            pickup_requested(d,row["id"],part["job"]) for part in take.get("comp",{}).get("sources",[])
        ),
        "Resolve the pickup or choose another take.",
    )
    extra = {
        key: number(p.get(key, 0), low, 47)
        for key, low in (("offsetExtra", -47), ("trimExtra", 0), ("tailExtra", 0))
    }
    delay = number(p.get("offset", 0), -120000, 120000)
    trim = number(p.get("trim", 0), 0, 120000)
    end = number(p.get("tail", 0), 0, 120000)
    require(abs(delay * 48 + extra["offsetExtra"]) <= 120000 * 48,
            "Keep take offsets within two minutes.")
    sample = (row["in"] + delay) * 48 + extra["offsetExtra"]
    length = take["samples"] - (trim + end) * 48 - extra["trimExtra"] - extra["tailExtra"]
    require(
        length > 480
        and 0 <= sample
        and sample + length <= mix_samples(st.results(ep)["conform"]["clock"]),
        "Trim or shift this take so it fits the program.",
    )
    require(
        p.get("heard") is True, "Listen and confirm that the take fits the performance."
    )
    choice = dict(
        job=job,
        cue=row["id"],
        basis=basis,
        **({"recordingBasis": take["basis"]} if take["basis"] != basis else {}),
        **{key: value for key, value in extra.items() if value},
        file=take["file"],
        sha=take["sha"],
        gain=number(p.get("gain", 0), -48, 12),
        trim=trim,
        tail=end,
        offset=delay,
        start=sample,
        samples=length,
        performer=take["profile"]["credit"],
        source=take["kind"],
        scope=take["profile"]["scope"],
        when=now(),
        fitMs=fit_ms(sample, length, row["out"]),
        clip=take["clipped"],
        operator=text(p.get("reviewer"), 72),
    )
    if take.get("comp"):
        choice["parents"] = [part["job"] for part in take["comp"]["sources"]]
    d["selected"][row["id"]] = choice


def reset(d):
    d.update(selected={}, takeRequest=None, dub=False)


def manual(d):
    reset(d)
    d["cast"] = {k: m for k, m in d["cast"].items() if m["kind"] == "actor"}
    d["adapterIds"] = {}


def proof(ep):
    d = ep["draft"]
    return fingerprint(
        dict(
            language=ep["signatures"].get("language"),
            picture=ep["signatures"].get("picture"),
            scene=ep["versions"].get("render"),
            mix=ep["versions"].get("mix"),
            cast=d["cast"],
            performances=d["selected"],
            bed=d["bed"],
            dialogueGain=d["dialogueGain"],
            bedGain=d["bedGain"],
            **({"bus":d["bus"]} if "bus" in d else {}),
        )
    )


def ready(ep):
    return (
        ep["signatures"].get("mix", {}).get("digest") == proof(ep)
        and "mix" in ep["versions"]
        and not selected_pickup(ep["draft"])
    )


def sign(ep, result, p):
    work_ready(ep)
    require(not selected_pickup(ep["draft"]), "Replace held takes or resolve pickups.")
    require(
        result and result["complete"] and p.get("job") == ep["versions"]["mix"],
        "Resolve missing takes, rights, clipping or missing music and effects.",
    )
    require(
        p.get("heard") is True and p.get("synced") is True,
        "Approve both the performance and the final synchronized sound.",
    )
    sig = dict(
        digest=proof(ep),
        director=text(p.get("director"), 72),
        mixer=text(p.get("mixer"), 72),
        when=now(),
        job=p["job"],
        listening=text(p.get("listening"), 360),
    )
    ep["signatures"]["mix"] = sig
    ep["draft"]["dub"] = True
    return sig


def spec_inputs(st, ep, kind):
    d = ep["draft"]
    inputs = {}
    if kind == "take" and (d.get("takeRequest") or {}).get("asset"):
        inputs["voice"] = st.data("assets", d["takeRequest"]["asset"])
    if kind == "take" and (plan := (d.get("takeRequest") or {}).get("comp")):
        row = getcue(d, d["takeRequest"]["lines"][0]["cue"])
        require(plan==comp_plan(st,ep,row,plan), "Review this edit against the current takes.")
    if kind == "mix":
        if d["bed"]:
            inputs["effects"] = st.data("assets", d["bed"]["asset"])
        # One session can supply hundreds of cues. Decode it once and
        # match each cue, basis, file and digest to the same recorded take.
        pending = {}
        stale = "A selected take is out of date. Choose it again."
        for row in spoken(d):
            choice = d["selected"].get(row["id"])
            if not choice:
                continue
            require(choice["basis"] == line_basis(ep, row), stale)
            basis = recording_basis(d, row, choice["job"], fallback=choice["basis"])
            pending.setdefault(choice["job"], set()).add(
                (row["id"], basis, choice["file"], choice["sha"])
            )
            require(
                choice["source"] != "generated" or d["mode"] != "manual",
                "A Manual mix requires human takes.",
            )
        for job in st.result_rows(list(pending)):
            require(job["episode"] == ep["id"], stale)
            selected = pending.pop(job["id"])
            for take in take_rows(job):
                selected.discard(
                    (take["cue"], take["basis"], take["file"], take["sha"])
                )
            require(not selected, stale)
        require(not pending, stale)
    return inputs
