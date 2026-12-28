"""Shared continuity records and episode findings outside undoable media edits."""

from datetime import date
import json
import unicodedata

from studio_access import CURRENT
from . import language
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
            clock = st.results(ep).get("conform", {}).get("clock")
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
    if shared:
        st.record(ep, action, receipt)
    else:
        st.update(ep, action, receipt | {"state": item["state"]})


def normalized(s):
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def memory(st, ep, value):
    query = normalized(text(value, 800, lines=True))
    matches = []
    for row in st.sql(
        "SELECT data FROM episodes WHERE project=? AND id<>? ORDER BY rowid",
        ep["project"],
        ep["id"],
    ):
        other = json.loads(row[0])
        if other["language"] != ep["language"] or not language.approved(other):
            continue
        for cue in other["draft"]["cues"]:
            if cue["en"] and normalized(cue["source"]) == query:
                matches.append(
                    dict(
                        episode=other["name"],
                        revision=other["rev"],
                        cue=cue["id"],
                        start=cue["in"],
                        speaker=cue["speaker"],
                        english=cue["en"],
                    )
                )
                if len(matches) >= 50:
                    return matches
    return matches
