"""Bounded, local episode routing. Each handoff is a normal version-fenced Studio job."""

from __future__ import annotations
from . import casting, master, language, treatments
from .core import Problem, code, fingerprint, now, one, require, text
from .providers import available

SCHEMA = """
CREATE TABLE IF NOT EXISTS routes(
 episode TEXT PRIMARY KEY, state TEXT NOT NULL, panel TEXT NOT NULL, detail TEXT NOT NULL,
 dirty INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0, retry TEXT
);
"""
ACTIVE = "state IN ('queued','running','stopping')"


def basis(ep):
    d = ep["draft"]
    return fingerprint(
        dict(
            reference=ep["versions"].get("conform"),
            delivery=master.intent(d),
            params={
                k: d.get(k)
                for k in (
                    "source",
                    "title",
                    "angle",
                    "audio",
                    "fields",
                    "order",
                    "tail",
                    "phase",
                    "mode",
                    "treatment",
                    "ranges",
                    "models",
                    "strength",
                    "size",
                    "sampleStart",
                    "sampleLength",
                    "audioTag",
                    "styled",
                )
            },
        )
    )


def status(st, episode):
    row = st.sql(
        "SELECT state,panel,detail,blocked FROM routes WHERE episode=?", episode
    ).fetchone()
    return dict(row) if row else None


def route(st, key, state, panel, message, *, dirty=0, blocked=0, retry=None):
    st.sql(
        "INSERT OR REPLACE INTO routes VALUES (?,?,?,?,?,?,?)",
        key,
        state,
        panel,
        message[:370],
        dirty,
        blocked,
        retry,
    )


def changed(st, ep):
    policy = ep.get("routing")
    if not policy or policy["basis"] != basis(ep) or ep["draft"]["mode"] != "automated":
        ep.pop("routing", None)
        st.sql("DELETE FROM routes WHERE episode=?", ep["id"])
        return
    st.sql("UPDATE routes SET dirty=1 WHERE episode=? AND blocked=0", ep["id"])


def decision(st, ep, action, p):
    key = ep["id"]
    require(ep["draft"]["mode"] == "automated", "Choose Automated mode first.")
    require(
        not st.sql(f"SELECT 1 FROM jobs WHERE episode=? AND {ACTIVE}", key).fetchone(),
        "Let the current job finish or cancel it before changing automation.",
    )
    if action == "stopFlow":
        ep.pop("routing", None)
        st.update(ep, "automation disabled", {})
        return
    if action == "resumeFlow":
        require(
            ep.get("routing") and ep["routing"]["basis"] == basis(ep),
            "Review the current recipe first.",
        )
        route(st, key, "ready", "picture", "Continuing approved work", dirty=1)
        st.update(ep, "automation resumed", {"approval": ep["routing"]["id"]})
        return
    d = ep["draft"]
    require(
        "conform" in ep["versions"] and d["confirmed"] and d["source"],
        "Approve the source and build a reference first.",
    )
    require(
        p.get("checked") is True and p.get("basis") == basis(ep),
        "Review the exact source and recipe before starting.",
    )
    policy = dict(
        id=code(),
        by=text(p.get("by"), 72),
        at=now(),
        basis=basis(ep),
        speech=None,
        translate=False,
        voice=False,
        providers={},
    )
    if master.wants_text(d):
        if p.get("speech"):
            policy["speech"] = one(p["speech"], language.LANGUAGES)
        policy["translate"] = p.get("translate") is True
        policy["voice"] = bool(master.wants_mix(d) and p.get("voice") is True)
    for name, requested in (
        ("whisper", policy["speech"]),
        ("qwen", policy["translate"]),
        ("kokoro", policy["voice"]),
    ):
        if requested:
            cfg = st.providers.get(name)
            require(
                cfg and available(cfg),
                f"Configure the requested {name} adapter or explicitly change the recipe.",
            )
            policy["providers"][name] = cfg["identity"]
    require(
        d["models"] == treatments.requirements(d, st.providers),
        "Picture provider changed. Verify the recipe again.",
    )
    ep["routing"] = policy
    route(st, key, "ready", "picture", "Checking the approved recipe", dirty=1)
    st.update(ep, "automation approved", policy)


def hold(st, key, detail, panel="picture"):
    route(st, key, "stopped", panel, detail, blocked=1)


def panel(kind):
    if kind in ("transcript", "translation", "language"):
        return "english"
    if kind in ("take", "mix"):
        return "voice"
    if kind == "master":
        return "delivery"
    return "media" if kind in ("probe", "conform") else "picture"


def stopped(st, ep, job, state, detail, transient=False):
    if job["kind"].startswith("export_"):
        return
    if not ep.get("routing"):
        return
    key = ep["id"]
    if (
        state == "failed"
        and transient
        and not job.get("previous")
        and not st.hold()
        and job["rev"] == ep["rev"]
    ):
        route(
            st,
            key,
            "retry",
            panel(job["kind"]),
            "Temporary file contention. One retry is available.",
            dirty=1,
            retry=job["id"],
        )
    elif state != "done":
        hold(
            st,
            key,
            detail or "Check the earlier job before continuing.",
            panel(job["kind"]),
        )
    else:
        route(st, key, "ready", panel(job["kind"]), "Checking the next step", dirty=1)


def restart(st):
    st.sql("""UPDATE routes SET blocked=1,dirty=0,state='stopped',retry=NULL,
             detail='The app stopped during processing. Review the job and resume this episode.'
             WHERE episode IN (SELECT episode FROM jobs WHERE state IN ('running','stopping'))""")
    if st.sql("SELECT 1 FROM routes WHERE dirty=1").fetchone():
        st.sql("UPDATE settings SET value='1' WHERE id='paused'")


def pending(st, e, who, rows):
    d = e["draft"]
    todo = {
        r["id"]: casting.line_basis(e, r)
        for r in rows
        if r["speaker"] == who and r["id"] not in d["selected"]
    }
    if not todo:
        return False
    for job in st.sql(
        "SELECT state,kind,result FROM jobs WHERE episode=? AND state='done' AND kind='take'",
        e["id"],
    ):
        for take in casting.take_rows(job):
            if todo.get(take["cue"]) == take["basis"]:
                todo.pop(take["cue"])
        if not todo:
            return False
    return bool(todo)


def next_step(st, e):
    v = e["versions"]
    d = e["draft"]
    policy = e["routing"]
    require(
        d["mode"] == "automated" and basis(e) == policy["basis"],
        "Review the current settings to resume.",
    )
    for k, val in policy["providers"].items():
        cfg = st.providers.get(k)
        require(
            cfg and cfg["identity"] == val and available(cfg),
            f"Restore the approved {k} adapter or revise automation.",
        )
    require(
        treatments.requirements(d, st.providers) == d["models"],
        "Check the approved picture model.",
    )

    def wait(where, reason):
        return None, where, reason, {}

    def run(task, **options):
        return task, panel(task), "Queued under the approved recipe", options

    if "sample" not in v:
        return run("sample")
    if not treatments.signed(e, "sample"):
        return wait("picture", "Review the sample and the fine detail checks.")
    if "render" not in v:
        return run("render")
    if not treatments.signed(e, "picture"):
        return wait("picture", "Check the full picture, then approve it.")
    if master.wants_text(d) and not language.approved(e):
        if not d["cues"]:
            if policy["speech"] and "transcript" not in v:
                return run("transcript", language=policy["speech"])
            return wait(
                "english",
                "Review the transcript or supply timed English."
                if "transcript" in v
                else "Add subtitles or import an SRT.",
            )
        missing = any(not r["en"] for r in d["cues"])
        if missing:
            if (
                policy["translate"]
                and "translation" not in v
                and all(r["source"] for r in d["cues"])
            ):
                return run("translation")
            return wait(
                "english",
                "Compare the draft with the source."
                if "translation" in v
                else "Complete the source or missing English.",
            )
        if any(r["uncertain"] for r in d["cues"]):
            return wait(
                "english", "Resolve each uncertain line and timing before approval."
            )
        if "language" not in v:
            return run("language")
        return wait(
            "english", "Review the exact wording and timing against the performance."
        )
    if master.wants_mix(d) and not (casting.ready(e) and d["dub"]):
        rows = casting.spoken(d)
        if not rows or not all(r["speaker"] for r in rows):
            return wait("english", "Assign every spoken line to a character.")
        pending_rows = [r for r in rows if r["id"] not in d["selected"]]
        if pending_rows:
            if policy["voice"]:
                for who in dict.fromkeys(r["speaker"] for r in pending_rows):
                    member = d["cast"].get(who, {})
                    if (
                        member.get("kind") == "stock"
                        and member.get("automaticEdition") == v["language"]
                        and member.get("provider") == policy["providers"]["kokoro"]
                        and member.get("automaticPlan") == policy["id"]
                        and pending(st, e, who, rows)
                    ):
                        return run(
                            "take",
                            kind="generated",
                            character=who,
                            session="Approved batch " + policy["id"][:8],
                            all=True,
                            authorized=True,
                            missingOnly=True,
                        )
            return wait(
                "voice",
                "Cast the remaining lines, then listen to and select each take.",
            )
        if not d["bed"]:
            return wait("voice", "Confirm the full-length music and effects stem.")
        if "mix" not in v:
            return run("mix")
        return wait(
            "voice", "Resolve mix warnings, then confirm performance and sound."
        )
    if "master" not in v:
        return run("master")
    if e["signatures"].get("release"):
        return wait("delivery", "Approved master available.")
    return wait("delivery", "Inspect the exported file and sign the release or revise.")


def advance(st):
    """Feed pending episodes in queue order, isolating deterministic holds to one episode."""
    if st.hold() or st.paused():
        return
    todo = st.sql(f"""SELECT episode,retry FROM routes
        WHERE dirty=1 AND blocked=0 AND NOT EXISTS(
            SELECT 1 FROM jobs WHERE jobs.episode=routes.episode AND {ACTIVE}
        ) ORDER BY rowid""").fetchall()
    for row in todo:
        key = row["episode"]
        if st.hold() or st.paused():
            break
        panel_name = "picture"
        try:
            e = st.get(key)
            if not e.get("routing"):
                with st.db:
                    st.sql("DELETE FROM routes WHERE episode=?", key)
                continue
            if row["retry"]:
                prior = st.job(row["retry"])
                require(
                    not prior["previous"]
                    and prior["episode"] == key
                    and e["rev"] == prior["rev"]
                    and fingerprint(e) == prior["fingerprint"],
                    "Inputs changed. Verify the failed job first.",
                )
                panel_name = panel(prior["kind"])
                st.retry(prior["id"])
                note = "Retrying transient file access once"
            else:
                kind, panel_name, note, options = next_step(st, e)
                if kind is None:
                    with st.db:
                        route(
                            st,
                            key,
                            "complete" if e["signatures"].get("release") else "review",
                            panel_name,
                            note,
                        )
                    continue
                if kind in ("transcript", "translation"):
                    e = st.change(key, e["rev"], "draft", dict(kind=kind, **options))
                if kind == "take":
                    e = st.change(key, e["rev"], "takeRequest", options)
                st.enqueue(key, e["rev"], kind)
            with st.db:
                route(st, key, "scheduled", panel_name, note)
        except (Problem, OSError) as exc:
            reason = (
                str(exc)
                if isinstance(exc, Problem)
                else "Check the configured local storage and providers."
            )
            with st.db:
                hold(st, key, reason, panel_name)


def stage_uploads(st, specs, project, inspect):
    """One new episode per already inspected inbox entry. DVD programs need an explicit selection."""
    from pathlib import Path

    project = st.data("projects", project)
    added = []
    for item in specs:
        name = Path(item["file"]).stem[:100].strip() or "Episode"
        e = st.import_source(project["id"], name, item)
        msg = "Check the program before starting."
        if inspect and not item["file"].lower().endswith(".iso"):
            try:
                st.enqueue(e["id"], e["rev"], "probe")
                msg = "Analysis queued"
            except Problem as exc:
                msg = str(exc)
            except OSError:
                msg = "Source saved. Check available space and start analysis again."
        added.append(dict(episode=e["id"], name=e["name"], detail=msg))
    return added
