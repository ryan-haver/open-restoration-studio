"""Single event-loop writer. Every command checks the edition the operator saw."""

from __future__ import annotations

import json
import sqlite3
from studio_access import CURRENT
from . import conversions

from . import (
    treatments,
    reconform,
    cadence,
    language,
    dialogue,
    casting,
    routing,
    editorial,
    notes,
    master,
    inspection,
    handoff,
)
from .core import (
    STAGES,
    MODES,
    Conflict,
    Problem,
    code,
    encode,
    fingerprint,
    ident,
    master_digest,
    mix_samples,
    now,
    number,
    one,
    require,
    safe,
    space,
    text,
)

DDL = """
CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS episodes (id TEXT PRIMARY KEY, project TEXT NOT NULL, rev INTEGER NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assets (id TEXT PRIMARY KEY, episode TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, episode TEXT NOT NULL, rev INTEGER NOT NULL, kind TEXT NOT NULL,
 state TEXT NOT NULL, queued TEXT NOT NULL, started TEXT, ended TEXT, lease TEXT, pid INTEGER,
 detail TEXT, progress REAL, fingerprint TEXT NOT NULL, inputs TEXT NOT NULL, result TEXT, previous TEXT
);
CREATE INDEX IF NOT EXISTS queue ON jobs(state,queued);
CREATE INDEX IF NOT EXISTS history ON jobs(episode,queued);
CREATE UNIQUE INDEX IF NOT EXISTS single_active ON jobs(episode) WHERE state IN ('queued','running','stopping');
CREATE TABLE IF NOT EXISTS decisions(seq INTEGER PRIMARY KEY, episode TEXT, rev INTEGER, event TEXT, at TEXT, receipt TEXT);
CREATE TABLE IF NOT EXISTS settings(id TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
PUBLIC_JOB = "id,episode,rev,kind,state,queued,started,ended,detail,progress,previous"
ACTIVE = ("queued", "running", "stopping")


def normalize(ep):
    # Older development editions remain available in history. Fill fields in
    # memory and require a fresh readback before any new release decision.
    d = ep["draft"]
    if "cast" not in d or "adapterIds" not in d:
        d = language.defaults() | casting.defaults() | d
        d["cues"] = [
            language.cue(row, row["in"], row["out"], row["id"])
            for row in d.get("cues", [])
        ]
        ep["draft"] = d
        ep["signatures"].pop("release", None)
    old = ep["signatures"].get("release")
    if old and not old.get("verification"):
        ep["signatures"].pop("release", None)
    return ep


def fresh(mode):
    return dict(
        mode=mode,
        title=1,
        angle=1,
        audio=0,
        fields="progressive",
        confirmed=False,
        **treatments.defaults(),
        **language.defaults(),
        **casting.defaults(),
        source=None,
        sourceRole="source",
    )


def validate_cues(rows, end, lead=0):
    require(
        isinstance(rows, list) and len(rows) <= 6000,
        "Use up to 6,000 subtitles in a cut.",
    )
    out = []
    previous = lead
    used = set()
    for index, row in enumerate(rows, 1):
        require(type(row) is dict, "Check subtitle format.")
        a, b = row.get("in"), row.get("out")
        require(
            type(a) is int and type(b) is int and previous <= a < b <= end,
            f"Check the order, overlap or end of subtitle {index}.",
        )
        cue = ident(row["id"]) if row.get("id") else code()
        require(cue not in used, "Duplicate subtitle ID. Reload and try again.")
        used.add(cue)
        out.append(language.cue(row, a, b, cue))
        previous = b
    return out


def amend(d, action, p, results):
    if action == "selection":
        d.update(treatments.defaults())
        d.update(
            title=number(p.get("title", 1), 1, 99),
            angle=number(p.get("angle", 1), 1, 9),
            audio=number(p.get("audio", 0), 0, 63),
            confirmed=False,
            cues=[],
            languageOK=False,
        )
        return "probe"
    if action == "confirm":
        require(
            "probe" in results and p.get("confirmed") is True,
            "Inspect the selected picture and listen before confirming.",
        )
        cadence.select(d, p, results["probe"])
        index = p.get("subtitleTrack")
        if index is not None:
            available = results["probe"].get("subs", [])
            index = number(index, 0, len(available)-1)
            require(available[index].get("text"), "Choose a text track. Bitmap tracks need separate OCR.")
        d["subtitleTrack"] = index
        d.update(treatments.defaults())
        d.update(confirmed=True, cues=[], languageOK=False, tail=p.get("tail") is True)
        return "conform"
    if action == "mode":
        treatments.reset_mode(d, one(p.get("mode"), MODES))
        if d["mode"] == "manual":
            casting.manual(d)
        return "sample"
    if action == "cues":
        require("conform" in results, "Set the program clock first.")
        measured = results["conform"]["clock"]
        rows = validate_cues(p.get("cues"), measured["end"], measured["lead"])
        if (
            rows != d["cues"]
            and d.get("imported")
            and d["originDraft"] == d["imported"]
        ):
            d["originDraft"] = "edited-" + d["imported"]
        d["cues"] = rows
        d["languageOK"] = False
        return "translation"
    raise Problem("This action is not available.")


def eligible(ep, kind):
    stages = ep["versions"]
    d = ep["draft"]
    require(d["source"], "Add source media first.")
    if kind == "probe":
        return
    if kind == "conform":
        require("probe" in stages and d["confirmed"], "Confirm the program first.")
    elif kind in ("sample", "render"):
        require("conform" in stages, "Prepare the reference first.")
        if kind == "render":
            require(
                treatments.signed(ep, "sample"),
                "Approve this sample before the full render.",
            )
    elif kind in ("transcript", "translation", "language", "take", "mix"):
        dialogue.eligible(ep, kind)
    elif kind == "master":
        dialogue.eligible(ep, kind)
        require(
            "render" in stages and treatments.signed(ep, "picture"),
            "Approve the full picture before delivery.",
        )
    else:
        raise Problem("Unknown operation.")


class Store:
    def __init__(self, root, providers=None):
        self.providers = providers or {}
        self.root = root
        for key in ("assets", "attempts", "editions", "inbox", "reviews", "receiving"):
            safe(root, key).mkdir(exist_ok=True)
        self.db = sqlite3.connect(safe(root, "production.sqlite3"), timeout=2)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(DDL + routing.SCHEMA + editorial.SCHEMA + notes.SCHEMA)
        with self.db:
            routing.restart(self)
            orphan = self.sql(
                "SELECT id,kind FROM jobs WHERE state IN ('running','stopping') LIMIT 1"
            ).fetchone()
            if orphan and orphan["kind"] in conversions.KINDS:
                self.sql("INSERT OR IGNORE INTO settings VALUES ('shutdown',?)", orphan["id"])
            interrupted = self.sql(
                "UPDATE jobs SET state='interrupted',ended=?,detail='Stopped during processing. Review and retry.' WHERE state IN ('running','stopping')",
                now(),
            )
            self.sql("INSERT OR IGNORE INTO settings VALUES ('paused','0')")
            if interrupted.rowcount or self.sql("SELECT 1 FROM jobs WHERE state='queued'").fetchone():
                self.sql("UPDATE settings SET value='1' WHERE id='paused'")
        self.guard = code()
        # Single-writer episode edits advance rev. Cache only the compact
        # presentation record, never a source draft, queue or approval decision.
        self._cards = {}

    def sql(self, q, *values):
        return self.db.execute(q, values)

    def close(self):
        self.db.close()

    def data(self, table, key):
        assert table in ("projects", "episodes", "assets")
        row = self.sql(f"SELECT data FROM {table} WHERE id=?", ident(key)).fetchone()
        require(row, "This item no longer exists.")
        return json.loads(row["data"])

    def record(self, ep, event, receipt):
        if actor := CURRENT.get():
            receipt = (receipt if isinstance(receipt, dict) else {"data": receipt}) | {"_actor": actor}
        self.sql(
            "INSERT INTO decisions(episode,rev,event,at,receipt) VALUES(?,?,?,?,?)",
            ep["id"],
            ep["rev"],
            event,
            now(),
            encode(receipt),
        )

    def project(self, p):
        with self.db:
            return self._insert_project(p)

    def setup_project(self, p):
        """A single form submission creates either both records or neither."""
        key = "setup:" + ident(p.get("requestId"))
        basis = fingerprint(p)
        with self.db:
            prior = self.sql("SELECT value FROM settings WHERE id=?", key).fetchone()
            if prior:
                saved = json.loads(prior[0])
                require(saved["basis"] == basis, "This setup already finished. Reopen Projects.")
                return saved["result"]
            if "template" in p:
                source = self.data("projects", p["template"])
                project = self._insert_project(dict(source, name=p.get("name")))
                if p.get("bible") is True:
                    terms = notes.book(self,"series." + source["id"])
                    self.sql("INSERT INTO notebooks VALUES(?,?,?)","series."+project["id"],1,encode(terms["entries"]))
                if p.get("titles") is True:
                    for row in self.sql("SELECT json_extract(data,'$.name') FROM episodes "
                                        "WHERE project=? ORDER BY rowid",source["id"]).fetchall():
                        self._insert_episode(project["id"],{"name":row[0]})
            else:
                project = self._insert_project(p)
            result = {"id": project["id"]}
            if "template" not in p and not p.get("fromInbox"):
                episode = self._insert_episode(project["id"], {"name": p.get("episode")})
                result["episode"] = episode["id"]
            self.sql(
                "INSERT INTO settings VALUES (?,?)", key,
                encode({"basis": basis, "result": result}),
            )
            return result

    def _insert_project(self, p):
        item = dict(
            id=code(),
            created=now(),
            name=text(p.get("name"), 80),
            language=text(p.get("language"), 48),
            mode=one(p.get("mode"), MODES),
            goal=one(p["goal"], master.GOALS) if p.get("goal") else None,
        )
        self.sql("INSERT INTO projects VALUES(?,?)", item["id"], encode(item))
        return item

    def episode(self, project, p):
        with self.db:
            return self._insert_episode(project, p)

    def _insert_episode(self, project, p):
        parent = self.data("projects", project)
        title = text(p.get("name"), 100)
        ep = dict(
            id=code(),
            project=project,
            name=title,
            language=parent["language"],
            rev=1,
            created=now(),
            draft=fresh(parent["mode"])
            | dict(goal=parent.get("goal"), audioTag="und", styled=False),
            versions={},
            signatures={},
        )
        self.sql(
            "INSERT INTO episodes VALUES(?,?,?,?)", ep["id"], project, 1, encode(ep)
        )
        self.record(ep, "created", {"mode": parent["mode"]})
        return ep

    def _batches(self, query, keys):
        # Stay below SQLite's parameter limit even on large series libraries.
        for start in range(0, len(keys), 500):
            batch = keys[start : start + 500]
            marks = ",".join("?" for _ in batch)
            yield from self.sql(f"{query} IN ({marks})", *batch)

    @staticmethod
    def _episode_record(record):
        ep = normalize(record)
        signed = ep["signatures"].get("release")
        if signed and (
            signed.get("digest") != master_digest(ep)
            or signed.get("rightsConfirmed") is not True
            or signed.get("tracksChecked") is not True
        ):
            ep["signatures"].pop("release")
        return ep

    def _check_masters(self, episodes):
        # Inspect the live receipt even when the draft summary is cached.
        # Skip potentially large input snapshots and per-frame evidence.
        candidates = [
            e["versions"]["master"] for e in episodes if e["versions"].get("master")
        ]
        rows = self._batches(
            """SELECT id, episode, json_extract(result,
                '$.masterSha256', '$.files."master.mkv".sha',
                '$.masterBytes', '$.files."master.mkv".size',
                '$.files."verification.json".sha', '$.passed', '$.goal', '$.decisions')
            FROM jobs WHERE kind='master' AND state='done' AND json_valid(result) AND id""",
            candidates,
        )
        evidence = {}
        for job, owner, raw in rows:
            sha, file_sha, size, file_size, verification, passed, goal, decisions = (
                json.loads(raw)
            )
            if (
                passed is True
                and isinstance(sha, str)
                and len(sha) == 64
                and sha == file_sha
                and type(size) is int
                and size > 0
                and size == file_size
                and isinstance(verification, str)
                and len(verification) == 64
            ):
                evidence[job, owner] = (sha, verification, goal, decisions)
        for ep in episodes:
            receipt = evidence.get((ep["versions"].get("master"), ep["id"]))
            if not receipt:
                ep["versions"].pop("master", None)
                ep["signatures"].pop("release", None)
                continue
            signed = ep["signatures"].get("release")
            if signed and receipt != (
                signed.get("file"),
                signed.get("verification"),
                master.intent(ep["draft"]) if "draft" in ep else ep["goal"],
                master.signed_inputs(ep),
            ):
                ep["signatures"].pop("release")

    def get(self, key, rev=None):
        ep = self._episode_record(self.data("episodes", key))
        self._check_masters([ep])
        if rev is not None and (type(rev) is not int or ep["rev"] != rev):
            raise Conflict(
                "This episode changed. Reload the new version before saving."
            )
        return ep

    def job(self, jid):
        row = self.sql("SELECT * FROM jobs WHERE id=?", ident(jid)).fetchone()
        require(row, "Unknown job.")
        return dict(row)

    def job_state(self, jid):
        row = self.sql("SELECT state FROM jobs WHERE id=?", ident(jid)).fetchone()
        require(row, "Unknown job.")
        return row[0]

    def result_rows(self, keys):
        # History includes a full episode snapshot in each inputs column.
        # Pollers and readback only need the status and the stage output.
        yield from self._batches(
            "SELECT id,episode,kind,state,result FROM jobs WHERE id",
            [ident(key) for key in keys],
        )

    def results(self, ep):
        versions = ep["versions"]
        results = {}
        for row in self.result_rows(versions.values()):
            require(
                row["episode"] == ep["id"]
                and row["state"] == "done"
                and versions.get(row["kind"]) == row["id"],
                "The stage does not match the current episode.",
            )
            results[row["kind"]] = json.loads(row["result"])
        require(
            len(results) == len(versions),
            "Missing stage result. Check the episode history.",
        )
        return results

    def update(self, ep, event, receipt):
        routing.changed(self, ep)
        rev = ep["rev"]
        prior = self.data("episodes", ep["id"])
        editorial.remember(self, prior, ep, event)
        before = prior["signatures"].get("release")
        after = ep["signatures"].get("release")
        transition = {"previousRevision": rev, "revision": rev+1}
        if before and before != after:
            transition["revoked"] = before.get("file")
        if after:
            transition["approved"] = after["file"]
        receipt = (receipt if isinstance(receipt, dict) else {"data":receipt}) | {"_transition":transition}
        ep["rev"] += 1
        ep["changed"] = now()
        if (
            self.sql(
                "UPDATE episodes SET rev=?,data=? WHERE id=? AND rev=?",
                ep["rev"],
                encode(ep),
                ep["id"],
                rev,
            ).rowcount
            != 1
        ):
            raise Conflict("Save superseded. Reload before continuing.")
        self.record(ep, event, receipt)

    def invalidate(self, ep, stage):
        dialogue.invalidate(ep, stage)

    def asset(self, key, rev, a):
        with self.db:
            return self._attach(key, rev, a)

    def import_source(self, project, name, asset):
        """A failed attachment must not leave a visible, empty episode."""
        with self.db:
            ep = self._insert_episode(project, {"name": name})
            return self._attach(ep["id"], ep["rev"], dict(asset, episode=ep["id"]))

    def disc_titles(self, project, asset, titles):
        """Create all unconfirmed programs from a single verified inbox image or none."""
        require(
            asset.get("inbox") is True and asset.get("role") == "source"
            and asset["file"].lower().endswith(".iso")
            and type(titles) is list and 1 <= len(titles) <= 40
            and all(type(n) is int and 1 <= n <= 99 for n in titles)
            and len(set(titles)) == len(titles),
            "Select one DVD image and up to 40 distinct titles from 1 to 99.",
        )
        created = []
        with self.db:
            for title in titles:
                name = asset["file"][:-4][:84].strip() or "Disc"
                ep = self._insert_episode(project, {"name": f"{name} · Title {title}"})
                copy = dict(asset, id=code(), episode=ep["id"])
                ep = self._attach(ep["id"], ep["rev"], copy)
                ep["draft"]["title"] = title
                self.update(ep, "disc title", {"title": title, "sha": asset["sha"]})
                created.append(dict(episode=ep["id"], name=ep["name"],
                                    detail="Analyze the title and confirm its soundtrack."))
        return created

    def _attach(self, key, rev, a):
        ep = self.get(key, rev)
        require(a["episode"] == key, "Asset does not belong to this episode.")
        self.sql("INSERT INTO assets VALUES(?,?,?)", a["id"], key, encode(a))
        if a["role"] == "source":
            self.invalidate(ep, "probe")
            ep["draft"] = fresh(ep["draft"]["mode"]) | dict(
                source=a["id"],
                goal=ep["draft"].get("goal"),
                styled=ep["draft"].get("styled", False),
                audioTag="und",
            )
        elif a["role"] in ("correction", "english", "effects", "take"):
            require(
                "conform" in ep["versions"], "Establish the program clock first."
            )
        else:
            raise Problem("Choose a supported media role.")
        self.update(ep, "media", {"asset": a["id"], "sha": a["sha"]})
        return ep

    def change(self, key, rev, action, p):
        with self.db:
            ep = self.get(key, rev)
            results = self.results(ep)
            if action == "applyMap":
                reconform.apply(self, ep, p)
            elif action == "restoreItem":
                require(p.get("checked") is True and not self.sql(
                    "SELECT 1 FROM jobs WHERE episode=? AND state IN ('queued','running','stopping')", key
                ).fetchone(), "Confirm the change and wait for episode jobs.")
                saved = editorial.compare(self, ep, p.get("seq"))
                require(saved["same"], "Restore only on the same reference.")
                kind = one(p.get("kind"), ("cue","shot","take"))
                choices = saved["ranges"] if kind == "shot" else saved["cues"]
                index = number(p.get("index"), 0, len(choices)-1)
                item = choices[index]
                d = ep["draft"]
                if kind == "cue":
                    rows = [r for r in d["cues"] if r["id"] != item["id"]] + [item]
                    stage = amend(d, "cues", {"cues": sorted(rows, key=lambda r:r["in"])}, results)
                elif kind == "shot":
                    ranges = d["ranges"]
                    match = next((i for i,r in enumerate(ranges)
                                  if (r["first"],r["end"]) == (item["first"],item["end"])), None)
                    require(match is not None, "Shot boundaries have changed.")
                    ranges[match] = item
                    treatments.review_shots(ep, results, {"ranges":ranges}, self)
                    stage = "sample"
                else:
                    take = saved["selected"].get(item["id"])
                    require(take, "Choose a checkpoint with a selected take.")
                    casting.choose_take(self, ep, dict(take, reviewer=p.get("reviewer"), heard=True))
                    stage = "mix"
                self.invalidate(ep, stage)
                self.update(ep, action, {"point":p["seq"], "kind":kind, "index":index})
            elif action in notes.ACTIONS:
                notes.edit(self, ep, action, p)
            elif action in editorial.ACTIONS:
                editorial.change(self, ep, action, p)
            elif action in ("startFlow", "resumeFlow", "stopFlow"):
                routing.decision(self, ep, action, p)
            elif action == "delivery":
                d = ep["draft"]
                goal = one(p.get("goal"), master.GOALS)
                audioTag = one(p.get("audioTag", "und"), master.TAGS)
                d.update(goal=goal, audioTag=audioTag, styled=p.get("styled") is True)
                self.invalidate(ep, "master")
                self.update(
                    ep, action, dict(goal=goal, audioTag=audioTag, styled=d["styled"])
                )
            elif action in dialogue.ACTIONS:
                dialogue.actions(self, ep, results, p, action)
            elif action == "approve":
                require(not notes.blockers(self, key), "Resolve blocking QC findings before release.")
                master.verify_plan(ep, results)
                result = results.get("master")
                require(
                    result
                    and result.get("passed")
                    and result.get("masterSha256")
                    == result["files"]["master.mkv"]["sha"]
                    and result.get("decisions") == master.signed_inputs(ep)
                    and result["goal"] == master.intent(ep["draft"])
                    and p.get("verification")
                    == result["files"]["verification.json"]["sha"]
                    and p.get("digest") == master_digest(ep),
                    "Verify this exact master before signing.",
                )
                require(
                    p.get("checked") is True
                    and p.get("compared") is True
                    and p.get("rights") is True,
                    "Check playback, a second client, every track and distribution permission.",
                )
                signature = dict(
                    digest=master_digest(ep),
                    name=text(p.get("name"), 64),
                    when=now(),
                    file=result["files"]["master.mkv"]["sha"],
                    verification=result["files"]["verification.json"]["sha"],
                    playback=text(p.get("playback"), 240),
                    tracksChecked=True,
                    rightsConfirmed=True,
                )
                ep["signatures"]["release"] = signature
                self.update(ep, "release", signature)
            elif action in ("reviewShot", "reopenPicture"):
                require(
                    not self.sql(
                        "SELECT 1 FROM jobs WHERE episode=? AND state IN ('queued','running','stopping')",
                        key,
                    ).fetchone(),
                    "Wait for the active job before changing shot checks.",
                )
                if action == "reviewShot":
                    receipt = inspection.decision(ep, results, p)
                else:
                    plan = inspection.plan(ep, results)
                    require(
                        plan
                        and p.get("job") == plan["job"]
                        and plan["stage"] in ep["signatures"]
                        and p.get("confirmed") is True,
                        "Confirm the exact signed comparison before reopening.",
                    )
                    ep["signatures"].pop(plan["stage"])
                    ep.get("inspections", {}).pop(plan["kind"], None)
                    self.invalidate(
                        ep, "render" if plan["kind"] == "sample" else "master"
                    )
                    receipt = dict(job=plan["job"], stage=plan["stage"])
                self.update(ep, action, receipt)
            elif action in ("recipe", "shots", "signPicture"):
                require("conform" in results, "Confirm the source clock first.")
                if action == "signPicture":
                    receipt = treatments.approve(ep, results, p)
                    self.invalidate(
                        ep, "render" if p["stage"] == "sample" else "master"
                    )
                    self.update(ep, action, receipt)
                else:
                    if action == "recipe":
                        treatments.recipe(ep, results, p, self)
                    else:
                        treatments.review_shots(ep, results, p, self)
                    self.invalidate(ep, "sample")
                    self.update(ep, action, {"settings": fingerprint(ep["draft"])})
            elif action == "fork":
                job = self.job(p.get("id"))
                require(
                    job["episode"] == key and job["state"] == "done" and job["kind"] in STAGES,
                    "Select a completed version from this episode.",
                )
                prior = normalize(json.loads(job["inputs"]))
                prior.setdefault("inspections", {})
                editorial.restore(self, ep, prior)
                self.invalidate(ep, job["kind"])
                if job["kind"] != "master" or json.loads(job["result"]).get(
                    "masterSha256"
                ):
                    ep["versions"][job["kind"]] = job["id"]
                self.update(ep, "fork", {"from": job["id"]})
            else:
                stage = amend(ep["draft"], action, p, results)
                if action == "mode":
                    ep.pop("routing", None)
                if action == "mode" and ep["draft"]["mode"] == "manual":
                    self.invalidate(ep, "transcript")
                self.invalidate(ep, stage)
                receipt = {"digest": master_digest(ep)}
                if action == "cues" and p.get("alignment") is not None:
                    require(
                        "transcript" in results and ep["draft"]["mode"] != "manual"
                        and p["alignment"] == ep["versions"].get("transcript"),
                        "Preview alignment against the current transcript first.",
                    )
                    receipt["alignmentReference"] = p["alignment"]
                self.update(ep, action, receipt)
        return ep

    def enqueue(self, key, rev, kind, previous=None):
        with self.db:
            ep = self.get(key, rev)
            require(
                not self.hold(), "Verify worker shutdown before processing more jobs."
            )
            if kind in conversions.KINDS:
                conversions.approved(ep, self.results(ep))
            else:
                eligible(ep, one(kind, STAGES))
            check = self.sql(
                "SELECT 1 FROM jobs WHERE episode=? AND state IN ('queued','running','stopping')",
                key,
            ).fetchone()
            if check:
                raise Conflict("This episode is already in the queue.")
            space(self.root)
            jid = code()
            self.sql(
                """INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,previous)
                        VALUES(?,?,?,?,'queued',?,?,?,?)""",
                jid,
                key,
                rev,
                kind,
                now(),
                fingerprint(ep),
                encode(ep),
                previous,
            )
            if ep.get("routing") and kind not in conversions.KINDS:
                routing.route(
                    self,
                    key,
                    "scheduled",
                    routing.panel(kind),
                    "Processing the requested stage",
                )
            self.record(ep, "queued", {"id": jid, "kind": kind})
        return jid

    def claim(self):
        routing.advance(self)
        if self.paused() or self.hold():
            return None
        with self.db:
            for row in self.sql(
                "SELECT id,episode,rev,fingerprint,kind FROM jobs WHERE state='queued' ORDER BY rowid"
            ):
                ep = self.get(row["episode"])
                if fingerprint(ep) != row["fingerprint"]:
                    self.sql(
                        "UPDATE jobs SET state='superseded',ended=?,detail='Inputs changed before processing.' WHERE id=?",
                        now(),
                        row["id"],
                    )
                    routing.stopped(
                        self,
                        ep,
                        dict(row),
                        "superseded",
                        "Inputs changed before processing.",
                    )
                    continue
                lease = code()
                self.sql(
                    "UPDATE jobs SET state='running',started=?,lease=? WHERE id=? AND state='queued'",
                    now(),
                    lease,
                    row["id"],
                )
                return self.job(row["id"])
        return None

    def specification(self, j):
        ep = json.loads(j["inputs"])
        a = self.data("assets", ep["draft"]["source"])
        require(a["episode"] == ep["id"], "Reconnect the original source.")
        return dict(
            root=str(self.root),
            asset=a,
            corrections=treatments.asset_map(self, ep),
            **casting.spec_inputs(self, ep, j["kind"]),
            id=j["id"],
            kind=j["kind"],
            lease=j["lease"],
            episode=ep,
            results=self.results(ep),
        )

    def progress(self, j, pid, step, percent):
        with self.db:
            self.sql(
                "UPDATE jobs SET pid=?,detail=?,progress=? WHERE id=? AND lease=? AND state='running'",
                pid,
                step,
                percent,
                j["id"],
                j["lease"],
            )

    def finish(self, j, state, detail, result=None, transient=False):
        with self.db:
            current = self.job(j["id"])
            if current["lease"] != j["lease"] or current["state"] not in (
                "running",
                "stopping",
            ):
                return
            ep = self.get(j["episode"])
            if state == "interrupted":
                # Keep the shutdown failure even if the row was already stopping.
                self.sql("UPDATE settings SET value='1' WHERE id='paused'")
            elif current["state"] == "stopping":
                state, detail = (
                    "cancelled",
                    "Cancelled. Earlier verified work is unchanged.",
                )
            elif (
                ep["rev"] != current["rev"] or fingerprint(ep) != current["fingerprint"]
            ):
                state, detail = (
                    "superseded",
                    "The inputs changed. The prior version remains active.",
                )
            if state == "done":
                require(
                    result
                    and result["lease"] == j["lease"]
                    and result["kind"] == j["kind"],
                    "Result belongs to a different attempt.",
                )
                folder = safe(self.root, "attempts", j["id"], "output")
                target = safe(self.root, "editions", j["id"])
                require(not target.exists(), "Edition already exists.")
                folder.rename(target)
                evidence = {"job": j["id"], "fingerprint": fingerprint(result)}
                if j["kind"] in conversions.KINDS:
                    # A derivative is never an approved input or a new episode revision.
                    self.record(ep, "converted", evidence)
                else:
                    self.invalidate(ep, j["kind"])
                    ep["versions"][j["kind"]] = j["id"]
                    self.update(ep, "published", evidence)
            routing.stopped(self, ep, current, state, detail, transient)
            self.sql(
                "UPDATE jobs SET state=?,ended=?,detail=?,result=?,progress=? WHERE id=? AND lease=?",
                state,
                now(),
                detail,
                encode(result) if state == "done" else None,
                100 if state == "done" else None,
                j["id"],
                j["lease"],
            )

    def cancel(self, jid):
        with self.db:
            j = self.job(jid)
            require(j["state"] in ACTIVE, "This job is already finished.")
            queued = j["state"] == "queued"
            if queued:
                routing.stopped(
                    self,
                    self.get(j["episode"]),
                    j,
                    "cancelled",
                    "Cancelled. Resume this episode deliberately.",
                )
            self.sql(
                "UPDATE jobs SET state=?,ended=?,detail=? WHERE id=?",
                "cancelled" if queued else "stopping",
                now() if queued else None,
                "Cancelled before processing. Previous versions are unchanged."
                if queued
                else "Stopping this job.",
                jid,
            )

    def retry(self, jid):
        j = self.job(jid)
        require(
            j["state"] in ("failed", "cancelled", "interrupted"),
            "Choose an interrupted job.",
        )
        latest = self.sql(
            "SELECT id FROM jobs WHERE episode=? ORDER BY rowid DESC LIMIT 1",
            j["episode"],
        ).fetchone()
        require(latest and latest["id"] == jid, "A newer attempt exists. Check Activity first.")
        return self.enqueue(j["episode"], j["rev"], j["kind"], jid)

    def shutdown_hold(self, job):
        with self.db:
            self.sql("INSERT OR REPLACE INTO settings VALUES ('shutdown',?)", job)
            self.sql("UPDATE settings SET value='1' WHERE id='paused'")

    def hold(self):
        row = self.sql("SELECT value FROM settings WHERE id='shutdown'").fetchone()
        return row[0] if row else None

    def acknowledge(self, job, checked):
        from .core import ownership
        from pathlib import Path

        require(
            checked is True and self.hold() == ident(job),
            "Verify the interrupted process and device first.",
        )
        for lab in {cfg["device"] for cfg in self.providers.values()}:
            with ownership(Path(lab), "gpu.lock"):
                pass
        old = self.job(job)
        if old["kind"] in conversions.KINDS:
            attempt = safe(self.root, "attempts", ident(job))
            # No input means the worker never received a conversion lease.
            if safe(attempt, "input.json").exists():
                conversions.clean_stage(self.root, old)
        with self.db:
            self.sql("DELETE FROM settings WHERE id='shutdown' AND value=?", job)
            self.record(self.get(old["episode"]), "shutdown checked", {"job": job})

    def paused(self):
        return (
            self.sql("SELECT value FROM settings WHERE id='paused'").fetchone()[0]
            == "1"
        )

    def pause(self, value):
        require(type(value) is bool, "Choose pause or resume.")
        require(
            value or not self.hold(), "Inspect the interrupted job before resuming."
        )
        with self.db:
            self.sql(
                "UPDATE settings SET value=? WHERE id='paused'", "1" if value else "0"
            )

    def _episode_cards(self):
        index = list(
            self.sql(
                "SELECT e.id,e.rev,r.state,r.panel,r.detail,r.blocked FROM episodes e "
                "LEFT JOIN routes r ON r.episode=e.id ORDER BY e.rowid DESC"
            )
        )
        cache = self._cards if not self.db.in_transaction else {}
        current = {}
        missing = []
        for row in index:
            key = (row["id"], row["rev"])
            if key in cache:
                current[key] = cache[key]
            else:
                missing.append(row["id"])
        for row in self._batches("SELECT data FROM episodes WHERE id", missing):
            ep = self._episode_record(json.loads(row[0]))
            ep["goal"] = master.intent(ep["draft"])
            ep["shotProgress"] = inspection.summary(ep)
            ep.pop("inspections", None)
            draft = ep.pop("draft")
            ep.update(
                mode=draft["mode"],
                source=bool(draft["source"]),
                confirmed=draft["confirmed"],
            )
            current[ep["id"], ep["rev"]] = encode(ep)

        items = []
        for key, rev, state, panel, detail, blocked in index:
            card = json.loads(current[key, rev])
            card["route"] = (
                dict(state=state, panel=panel, detail=detail, blocked=blocked)
                if state is not None
                else None
            )
            items.append(card)
        # Never retain rolled-back records. Reads always recheck the live job
        # evidence, even if the episode revision itself did not change.
        if not self.db.in_transaction:
            self._cards = current
        self._check_masters(items)
        return items

    def overview(self):
        projects = [
            json.loads(r[0])
            for r in self.sql("SELECT data FROM projects ORDER BY rowid DESC")
        ]
        items = self._episode_cards()
        jobs = [
            dict(r)
            for r in self.sql(
                f"""SELECT {PUBLIC_JOB} FROM jobs
                WHERE state IN ('queued','running','stopping')
                    OR rowid IN (SELECT rowid FROM jobs ORDER BY rowid DESC LIMIT 200)
                    OR (state IN ('failed','interrupted')
                        AND rowid IN (SELECT MAX(rowid) FROM jobs GROUP BY episode))
                ORDER BY rowid DESC"""
            )
        ]
        return dict(
            projects=projects,
            episodes=items,
            jobs=jobs,
            paused=self.paused(),
            hold=self.hold(),
            guard=self.guard,
        )

    def view(self, key):
        ep = self.get(key)
        versions = self.results(ep)
        assets = [
            json.loads(r[0])
            for r in self.sql(
                "SELECT data FROM assets WHERE episode=? ORDER BY rowid DESC", key
            )
        ]
        jobs = [
            dict(r)
            for r in self.sql(
                f"SELECT {PUBLIC_JOB} FROM jobs WHERE episode=? ORDER BY rowid DESC",
                key,
            )
        ]
        return dict(
            **ep,
            results=versions,
            mixSamples=mix_samples(versions['conform']['clock']) if 'conform' in versions else None,
            inspection=inspection.plan(ep, versions),
            assets=assets,
            jobs=jobs,
            digest=master_digest(ep),
            **dialogue.view(self, ep, versions),
            editHistory=editorial.summary(self, key),
            bible=notes.book(self, "series." + ep["project"]),
            issues=notes.book(self, "qc." + key),
            route=routing.status(self, key),
            planBasis=routing.basis(ep),
            goal=master.intent(ep["draft"]),
            deliveryBytes=master.cost(ep, versions),
            packageDigest=(
                fingerprint(handoff.manifest(versions["master"]))
                if "master" in versions and ep["signatures"].get("release")
                else None
            ),
        )
