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
ACTIONS = {"saveTerm", "removeTerm", "fileIssue", "replyIssue"}
FIELDS = (
    "source",
    "english",
    "aliases",
    "pronunciation",
    "dialect",
    "relations",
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
        require(len(item["thread"]) <= 200, "Start a follow-up after 200 notes.")
        if item["severity"] == "block" and item["state"] != "closed":
            ep["signatures"].pop("release", None)
    data = encode(rows)
    require(
        len(rows) <= 1000 and len(data.encode()) <= 2_000_000,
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


def memory(st, ep, value, similar=False):
    query = normalized(text(value, 800, lines=True))
    matches = []
    related = []
    # Prefer exact matches. Compare adjacent characters even in unspaced scripts.
    query_pairs = pairs(query) if similar and 4 <= len(query) <= 160 else None
    for row in st.sql(
        "SELECT data FROM episodes WHERE project=? AND id<>? ORDER BY rowid",
        ep["project"],
        ep["id"],
    ):
        other = json.loads(row[0])
        if other["language"] != ep["language"] or not language.approved(other):
            continue
        for cue in other["draft"]["cues"]:
            if not cue["en"]:
                continue
            source = normalized(cue["source"])
            exact = source == query
            if not exact:
                if (
                    not query_pairs
                    or not len(query) * 0.6 <= len(source) <= len(query) * 1.6
                ):
                    continue
                common = (query_pairs & pairs(source)).total()
                score = 2 * common / (len(query) + len(source) - 2)
                if score < 0.72:
                    continue
            item = dict(
                episode=other["name"],
                revision=other["rev"],
                cue=cue["id"],
                start=cue["in"],
                speaker=cue["speaker"],
                english=cue["en"],
            )
            if exact:
                matches.append(item)
                if len(matches) == 50:
                    return matches
            else:
                related.append(
                    dict(
                        item,
                        source=cue["source"],
                        similarity=min(99, round(score * 100)),
                    )
                )
                related.sort(key=lambda x: -x["similarity"])
                del related[10:]
    matches.extend(related[: 50 - len(matches)])
    return matches
