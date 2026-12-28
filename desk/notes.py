"""Shared continuity records and episode findings outside undoable media edits."""

from collections import Counter
from datetime import date, datetime
from statistics import median
import json
import unicodedata

from studio_access import CURRENT
from . import language, regions
from .core import Conflict, Problem, code, encode, now, number, one, require, text

SCHEMA = """
CREATE TABLE IF NOT EXISTS notebooks (
 scope TEXT PRIMARY KEY, revision INTEGER NOT NULL, body TEXT NOT NULL
);
"""
MAX_NOTEBOOK_BYTES = 2_000_000
ACTIONS = {"saveTerm", "removeTerm", "fileIssue", "replyIssue"}
FIELDS = (
    "source",
    "english",
    "aliases",
    "pronunciation",
    "dialect",
    "relations",
    "address",
    "usage",
    "context",
)


def book(st, scope):
    row = st.sql("SELECT revision,body FROM notebooks WHERE scope=?", scope).fetchone()
    return (
        dict(rev=row[0], entries=json.loads(row[1])) if row else dict(rev=0, entries=[])
    )


def blockers(st, key):
    return sum(
        row["severity"] == "block" and row["state"] != "closed"
        for row in book(st, "qc." + key)["entries"]
    )


def author():
    return (CURRENT.get() or {}).get("id", "local")


def edit(st, ep, action, p):
    shared = action in ("saveTerm", "removeTerm")
    scope = "series." + ep["project"] if shared else "qc." + ep["id"]
    advancing = False
    released = ep["signatures"].get("release")
    current = book(st, scope)
    if type(p.get("bookRev")) is not int or p["bookRev"] != current["rev"]:
        raise Conflict("The notebook changed. Reload before editing.")
    rows = current["entries"]
    item = next((x for x in rows if x["id"] == p.get("id")), None)
    if action in ("removeTerm", "replyIssue") or p.get("id"):
        require(item, "Reload this notebook entry.")
    if action == "removeTerm":
        rows.remove(item)
    elif action == "saveTerm":
        values = {
            k: text(
                p.get(k, ""),
                400 if k in ("usage", "context") else 128,
                blank=k not in ("source", "english"),
                lines=True,
            )
            for k in FIELDS
        }
        if not item:
            item = {"id": code()}
            rows.append(item)
        item.update(**values, updated=now(), author=author())
    else:
        owner = text(p.get("owner", ""), 72, blank=True)
        due = text(p.get("due", ""), 10, blank=True)
        if due:
            try:
                due = date.fromisoformat(due).isoformat()
            except ValueError as exc:
                raise Problem("Choose a valid deadline.") from exc
        if action == "fileIssue":
            results = st.results(ep)
            clock = results.get("conform", {}).get("clock")
            require(clock, "Prepare the reference first.")
            item = dict(
                id=code(),
                thread=[],
                state="open",
                reference=ep["versions"]["conform"],
                frame=number(p.get("frame"), 0, clock["frames"] - 1),
                track=one(
                    p.get("track"), ("picture", "captions", "voice", "mix", "delivery")
                ),
                severity=one(p.get("severity"), ("block", "review", "note")),
            )
            if p.get("inspected") is not None:
                require(
                    p["inspected"]
                    in (ep["versions"].get("render"), ep["versions"].get("sample")),
                    "Review the current treatment before filing this finding.",
                )
                kind = (
                    "render"
                    if p["inspected"] == ep["versions"].get("render")
                    else "sample"
                )
                start, end = results[kind]["range"]
                require(
                    start <= item["frame"] < end,
                    "Choose a frame inside the inspected treatment.",
                )
                item["inspected"] = p["inspected"]
            if p.get("area") is not None:
                ref = results["conform"]
                require(
                    p.get("reference") == item["reference"],
                    "Mark the current reference.",
                )
                item["area"] = regions.box(p["area"], *ref["localSize"])
            rows.append(item)
        else:
            state = one(p.get("state"), ("open", "recheck", "closed"))
            require(
                state != "closed" or item["state"] == "recheck",
                "Submit the repair for recheck before closing.",
            )
            # A full notebook must always permit repair and subsequent closure.
            # Once full, no new finding, repeated reply or backwards transition
            # can increase its size. The existing history stays intact.
            advancing = (item["state"], state) in {("open", "recheck"), ("recheck", "closed")}
            item["state"] = state
        item.update(owner=owner, due=due)
        item["thread"].append(
            dict(
                author=author(),
                at=now(),
                state=item["state"],
                owner=owner,
                due=due,
                revision=ep["rev"],
                note=text(p.get("note"), 600, lines=True),
            )
        )
        require(advancing or len(item["thread"]) <= 200, "Start a follow-up after 200 notes.")
        if item["severity"] == "block" and item["state"] != "closed":
            ep["signatures"].pop("release", None)
    data = encode(rows)
    require(
        advancing or (len(rows) <= 1000 and len(data.encode()) <= MAX_NOTEBOOK_BYTES),
        "Notebook capacity reached.",
    )
    st.sql(
        "INSERT INTO notebooks VALUES(?,?,?) ON CONFLICT(scope) DO UPDATE SET "
        "revision=excluded.revision,body=excluded.body",
        scope,
        current["rev"] + 1,
        data,
    )
    receipt = dict(item=item["id"], bookRevision=current["rev"] + 1)
    if not shared:
        receipt["state"] = item["state"]
    if released and not ep["signatures"].get("release"):
        st.update(ep, action, receipt)
    else:
        # A notebook reply does not supersede an in-flight media render.
        st.record(ep, action, receipt)


def review_tasks(st, offset=0):
    """Live assignments and explicit mentions. Keep comment text in the QC notebook."""
    import re

    require(type(offset) is int and 0 <= offset <= 2**31, "Choose a valid inbox page.")
    me = author()
    local = CURRENT.get() is None
    mention = re.compile(r"(?<![a-zA-Z0-9@._-])@" + re.escape(me) + r"(?![a-zA-Z0-9@_-]|\.+[a-zA-Z0-9@_-])")
    tasks = []
    for row in st.sql(
        "SELECT e.project,e.id,n.body FROM episodes e JOIN notebooks n ON n.scope='qc.'||e.id"
    ):
        for item in json.loads(row["body"]):
            if item["state"] == "closed":
                continue
            assigned = item["owner"] == me
            tagged = not local and any(mention.search(entry["note"]) for entry in item["thread"])
            if not (local or assigned or tagged):
                continue
            tasks.append(dict(
                project=row["project"], episode=row["id"], id=item["id"],
                track=item["track"], frame=item["frame"], state=item["state"],
                severity=item["severity"], due=item["due"],
                reason="Open" if local else "Assigned" if assigned else "Mentioned",
            ))
    tasks.sort(key=lambda t: (t["severity"] != "block", t["due"] or "9999-12-31", t["id"]))
    return dict(format="studio-review-inbox-v1", total=len(tasks), offset=offset,
                items=tasks[offset:offset + 50])


def forecast(st, project):
    """Estimate outstanding single-worker work from comparable finished jobs."""
    pending = st.sql(
        "SELECT j.kind,COUNT(*) FROM jobs j JOIN episodes e ON e.id=j.episode "
        "WHERE e.project=? AND j.state='queued' GROUP BY j.kind ORDER BY MIN(j.queued)",
        project,
    ).fetchall()
    estimates = []
    for kind, count in pending:
        samples = []
        for started, ended, result in st.sql(
            "SELECT j.started,j.ended,json_extract(j.result,'$.files') FROM jobs j JOIN episodes e ON e.id=j.episode "
            "WHERE e.project=? AND j.state='done' AND j.kind=? AND j.started IS NOT NULL "
            "AND j.ended IS NOT NULL AND j.result IS NOT NULL ORDER BY j.ended DESC LIMIT 20",
            project,
            kind,
        ):
            seconds = (
                datetime.fromisoformat(ended) - datetime.fromisoformat(started)
            ).total_seconds()
            files = json.loads(result) if result else None
            if (
                seconds > 0
                and files
                and all(type(f.get("size")) is int for f in files.values())
            ):
                samples.append((seconds, sum(f["size"] for f in files.values())))
        item = dict(kind=kind, queued=count, samples=len(samples))
        if len(samples) >= 3:
            item.update(
                seconds=round(median(s[0] for s in samples) * count, 2),
                outputBytes=round(median(s[1] for s in samples) * count),
            )
        estimates.append(item)
    return estimates


def report(st, project):
    st.data("projects", project)
    rows = []
    for r in st.sql(
        "SELECT data FROM episodes WHERE project=? ORDER BY rowid", project
    ):
        ep = json.loads(r[0])
        issues = book(st, "qc." + ep["id"])["entries"]
        rows.append(
            dict(
                episode=ep["id"],
                name=ep["name"],
                revision=ep["rev"],
                cues=len(ep["draft"]["cues"]),
                selected=len(ep["draft"]["selected"]),
                holds=sum(
                    x["severity"] == "block" and x["state"] != "closed" for x in issues
                ),
                assignments=[
                    {
                        k: x[k]
                        for k in (
                            "id",
                            "track",
                            "severity",
                            "frame",
                            "owner",
                            "due",
                            "state",
                        )
                    }
                    for x in issues
                    if x["state"] != "closed"
                ],
            )
        )
    jobs = {
        r[0]: r[1]
        for r in st.sql(
            "SELECT j.state,count(*) FROM jobs j JOIN episodes e ON "
            "j.episode=e.id WHERE e.project=? GROUP BY j.state",
            project,
        )
    }
    assets = st.sql(
        "SELECT COALESCE(sum(json_extract(a.data,'$.size')),0) FROM assets a JOIN episodes e "
        "ON a.episode=e.id WHERE e.project=?",
        project,
    ).fetchone()[0]
    return dict(
        format="studio-workload-v1",
        at=now(),
        project=project,
        jobs=jobs,
        assetBytes=assets,
        queueForecast=forecast(st, project),
        episodes=rows,
        total={k: sum(r[k] for r in rows) for k in ("holds", "cues", "selected")},
    )


def normalized(s):
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def pairs(value):
    return Counter(zip(value, value[1:], strict=False))


def speaker_aliases(st, project, speaker):
    """Only use an alias when both names identify one unambiguous entry."""
    if not speaker:
        return set()
    entries = book(st, "series." + project)["entries"]
    groups = [
        {
            normalized(term)
            for term in (x["source"], x["english"], *x.get("aliases", "").replace("，", ",").split(","))
            if term.strip()
        }
        for x in entries
    ]
    matching = [group for group in groups if speaker in group]
    if len(matching) != 1:
        return {speaker}
    counts = Counter(value for group in groups for value in group)
    return {value for value in matching[0] if counts[value] == 1}


def memory(st, ep, value, similar=False, *, speaker="", kind=""):
    query = normalized(text(value, 800, lines=True))
    who = normalized(text(speaker, 72, blank=True))
    aliases = speaker_aliases(st, ep["project"], who)
    one(kind, ("", *language.TYPES))
    # Preserve stable episode order within a rank. A later episode may contain
    # the same speaker even after fifty exact phrases in different contexts.
    matches = [[] for _ in range(4)]
    related = []
    query_pairs = pairs(query) if similar and 4 <= len(query) <= 160 else None
    for row in st.sql(
        "SELECT data FROM episodes WHERE project=? AND id<>? ORDER BY rowid",
        ep["project"],
        ep["id"],
    ):
        other = json.loads(row[0])
        if other["language"] != ep["language"] or not language.approved(other):
            continue
        for n, cue in enumerate(other["draft"]["cues"], 1):
            if not cue["en"] or cue.get("uncertain"):
                continue
            source = normalized(cue["source"])
            exact = source == query
            if not exact:
                if not query_pairs or not len(query) * 0.6 <= len(source) <= len(query) * 1.6:
                    continue
                common = (query_pairs & pairs(source)).total()
                score = 2 * common / (len(query) + len(source) - 2)
                if score < 0.72:
                    continue
            warnings = []
            same_kind = not kind or cue.get("kind") == kind
            same_speaker = not who or normalized(cue["speaker"]) in aliases
            rank = (0 if same_kind else 2) + (0 if same_speaker else 1)
            if exact and len(matches[rank]) == 50:
                continue
            if not same_speaker:
                warnings.append("Different or unknown speaker")
            if not same_kind:
                warnings.append("Different or unknown cue type")
            item = dict(
                episode=other["name"],
                episodeId=other["id"],
                revision=other["rev"],
                edition=other["versions"]["language"],
                cue=cue["id"],
                number=n,
                start=cue["in"],
                speaker=cue["speaker"],
                kind=cue.get("kind", ""),
                meaning=cue.get("meaning", ""),
                english=cue["en"],
                source=cue["source"],
                warnings=warnings,
            )
            if exact:
                matches[rank].append(item)
            else:
                item["similarity"] = min(99, round(score * 100))
                related.append((rank, item))
                related.sort(key=lambda x: (x[0], -x[1]["similarity"]))
                del related[10:]
    ordered = [item for bucket in matches for item in bucket]
    ordered.extend(item for _, item in related)
    return ordered[:50]
