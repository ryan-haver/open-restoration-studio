"""Private snapshot of one idle production workspace, including referenced inbox media.

A backup is a review and production record. It excludes installation paths, model
weights, recomputable caches, worker scratch and other files in the inbox.
Restore only your own verified bundles, to a previously absent directory.
"""

from __future__ import annotations
from contextlib import closing
from hashlib import sha256
import review_audio
import json
import os
import ntpath
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import zipfile

from .core import (
    FREE_RESERVE,
    MIB,
    digest,
    encode,
    fingerprint,
    ident,
    master_digest,
    now,
    require,
    safe,
)

INDEX = "studio-index.json"
BUFFER = 4 * MIB


def dbfile(path):
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5))


def backup_db(path, out):
    require(not out.exists(), "Choose a new database copy.")
    with dbfile(path) as source, closing(sqlite3.connect(out)) as dest:
        source.backup(dest, pages=512, sleep=0.1)
        review_audio.audit(dest)
        require(
            dest.execute("pragma integrity_check").fetchone() == ("ok",),
            "Check the workspace ledger.",
        )


def reserved(name):
    # Production backups must remain readable on Windows and Linux.
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    return PureWindowsPath(name).is_reserved() or any(c in '<>"|?*' for c in name)


def clean(name):
    path = PurePosixPath(name)
    parts = path.parts
    require(
        parts
        and str(path) == name
        and not path.is_absolute()
        and all(
            p not in ("", ".", "..")
            and ":" not in p
            and "\\" not in p
            and p.rstrip(" .") == p
            and not reserved(p)
            and all(ord(c) > 31 for c in p)
            for p in parts
        ),
        "Check names and folder layout before restoring.",
    )
    require(
        name == "production.sqlite3"
        or (len(parts) == 2 and parts[0] in ("assets", "inbox"))
        or (
            len(parts) == 3
            and parts[0] in ("reviews", "editions")
            and ident(parts[1])
            and (parts[0] != "reviews" or parts[2] == "reviews.sqlite3")
        ),
        "This bundle has an unrecognized entry.",
    )
    return parts


def required(db):
    yield "production.sqlite3", None
    with dbfile(db) as con:
        require(
            con.execute("pragma integrity_check").fetchone() == ("ok",),
            "Check the production database.",
        )
        require(
            not con.execute(
                "SELECT 1 FROM jobs WHERE state IN ('running','stopping')"
            ).fetchone(),
            "Let active jobs finish before taking a backup.",
        )
        for (row,) in con.execute("SELECT data FROM assets"):
            item = json.loads(row)
            yield (
                ("inbox/" if item.get("inbox") else "assets/") + item["file"],
                item["sha"],
            )
        for uid, raw in con.execute("SELECT id,result FROM jobs WHERE state='done'"):
            job = json.loads(raw)
            for name, desc in job["files"].items():
                yield f"editions/{ident(uid)}/{name}", desc["sha"]
            yield f"editions/{uid}/result.json", fingerprint(job)


def project_copy(db, out, project):
    """Build a clean database from selected rows. Never copy discarded pages."""
    from . import editorial, notes, routing, store

    require(not out.exists(), "Choose a new database copy.")
    with dbfile(db) as source, closing(sqlite3.connect(out)) as dest:
        require(
            source.execute(
                "SELECT 1 FROM projects WHERE id=?", (ident(project),)
            ).fetchone(),
            "Select an existing project.",
        )
        require(
            not source.execute("SELECT 1 FROM settings WHERE id='shutdown'").fetchone(),
            "Resolve the worker shutdown hold before archiving a project.",
        )
        dest.executescript(store.DDL + routing.SCHEMA + editorial.SCHEMA + notes.SCHEMA)
        tables = {
            r[0]
            for r in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        where = {
            "projects": "id=?",
            "episodes": "project=?",
            "notebooks": "scope='series.'||? OR scope IN (SELECT 'qc.'||id FROM episodes WHERE project=?)",
        }
        for table in ("assets", "jobs", "routes", "edit_states", "decisions"):
            where[table] = "episode IN (SELECT id FROM episodes WHERE project=?)"
        require(
            tables == set(where) | {"settings"},
            "Use a full backup for this workspace version.",
        )
        with dest:
            for table, condition in where.items():
                query = source.execute(
                    f"SELECT * FROM {table} WHERE {condition} ORDER BY rowid",
                    (project,) * condition.count("?"),
                )
                slots = ",".join("?" for _ in query.description)
                dest.executemany(f"INSERT INTO {table} VALUES ({slots})", query)
            dest.execute("INSERT INTO settings VALUES ('paused','1')")
            dest.execute("INSERT INTO settings SELECT 'archive',?", (project,))
        return {r[0] for r in dest.execute("SELECT id FROM jobs")}


def catalog(root, inbox, *, database_copy=None, review_jobs=None, relink=False):
    files = {}
    folded = {}
    digests = {}
    candidates = None
    for name, signature in required(
        database_copy or safe(root, "production.sqlite3", file=True)
    ):
        parts = clean(name)
        if name in files:
            require(
                files[name][1] == signature,
                "One inbox name points to different source versions. Restore the original filenames.",
            )
            continue
        require(
            name.casefold() not in folded, "Resolve ambiguous file names before backup."
        )
        folded[name.casefold()] = name
        if parts[0] == "inbox" and relink and not safe(inbox, *parts[1:]).exists():
            from .intake import inventory

            matches = []
            if candidates is None:
                candidates = inventory(inbox)
            for item in candidates:
                if Path(item["name"]).suffix.lower() != Path(name).suffix.lower():
                    continue
                candidate = safe(inbox, item["name"], file=True)
                if candidate not in digests:
                    digests[candidate] = digest(candidate)
                if digests[candidate] == signature:
                    matches.append(candidate)
            require(
                len(matches) == 1,
                "Relink needs one unique, identical source of the same type in the inbox.",
            )
            path = matches[0]
        else:
            path = (
                safe(inbox, *parts[1:], file=True)
                if parts[0] == "inbox"
                else safe(root, *parts, file=True)
            )
        if name == "production.sqlite3" and database_copy:
            path = database_copy
        files[name] = (path, signature)
    reviews = safe(root, "reviews")
    for folder in reviews.iterdir():
        if review_jobs is not None and folder.name not in review_jobs:
            continue
        name = ident(folder.name)
        path = safe(root, "reviews", name, "reviews.sqlite3")
        if path.exists():
            files[f"reviews/{name}/reviews.sqlite3"] = (
                safe(root, "reviews", name, "reviews.sqlite3", file=True),
                None,
            )
    size = sum(p.stat().st_size for p, _ in files.values())
    extra = sum(
        p.stat().st_size
        + sum(x.stat().st_size for x in [Path(str(p) + "-wal")] if x.is_file())
        for name, (p, _) in files.items()
        if database(name)
    )
    return files, size + extra * 2 + len(files) * 2048 + 64 * MIB


def database(name):
    return name == "production.sqlite3" or name.startswith("reviews/")


def transfer(source, target=None, *, expected=None):
    n = 0
    h = sha256()
    while data := source.read(BUFFER):
        n += len(data)
        if expected is not None:
            require(n <= expected, "Unexpected backup entry length.")
        h.update(data)
        if target is not None:
            target.write(data)
    require(expected is None or n == expected, "The copy ended early.")
    return dict(size=n, sha=h.hexdigest())


def check_contents(root):
    from .store import normalize

    db = safe(root, "production.sqlite3", file=True)
    # A DVD image can supply many titles. Reuse only the exact same
    # path and verified digest within this readback of the restored tree.
    checked_inbox = set()
    for name, sha in required(db):
        if name.startswith("inbox/") and (name, sha) in checked_inbox:
            continue
        f = safe(root, *clean(name), file=True)
        if sha:
            require(
                digest(f) == sha,
                "Restore readback failed. Keep the previous workspace.",
            )
            if name.startswith("inbox/"):
                checked_inbox.add((name, sha))
    with dbfile(db) as con:
        episodes = 0
        released = 0
        for (raw,) in con.execute("SELECT data FROM episodes"):
            ep = normalize(json.loads(raw))
            episodes += 1
            for kind, jid in ep["versions"].items():
                row = con.execute(
                    "SELECT result FROM jobs WHERE id=? AND episode=? AND kind=? AND state='done'",
                    (jid, ep["id"], kind),
                ).fetchone()
                require(row, "This episode refers to a missing edition.")
                result = json.loads(row[0])
                require(
                    json.loads(
                        safe(
                            root, "editions", ident(jid), "result.json", file=True
                        ).read_bytes()
                    )
                    == result,
                    "The stored version is inconsistent with its record.",
                )
            sig = ep["signatures"].get("release")
            if sig:
                released += 1
                require(
                    sig["digest"] == master_digest(ep)
                    and sig.get("verification")
                    == digest(
                        safe(
                            root,
                            "editions",
                            ep["versions"]["master"],
                            "verification.json",
                            file=True,
                        )
                    )
                    and digest(
                        safe(
                            root,
                            "editions",
                            ep["versions"]["master"],
                            "master.mkv",
                            file=True,
                        )
                    )
                    == sig["file"],
                    "The restored master differs from its release decision.",
                )
        for f in root.glob("reviews/*/reviews.sqlite3"):
            with dbfile(f) as review:
                review_audio.audit(review)
                require(
                    review.execute("pragma integrity_check").fetchone() == ("ok",),
                    "The review ledger is incomplete.",
                )
        return dict(episodes=episodes, approved=released)


def entry_list(z):
    files = z.infolist()
    names = [f.filename for f in files]
    require(
        names
        and names[-1] == INDEX
        and len(names) == len(set(x.casefold() for x in names))
        and files[-1].file_size <= 128 * MIB,
        "Invalid or incomplete production bundle.",
    )
    require(
        all(f.compress_type == zipfile.ZIP_STORED and not f.is_dir() for f in files),
        "Use a Studio ZIP64 backup.",
    )
    manifest = json.loads(z.read(INDEX))
    require(
        manifest["format"] == "restoration-studio/1"
        and "production.sqlite3" in names
        and set(manifest["files"]) == set(names[:-1]),
        "Check this bundle's index and format.",
    )
    for f in files[:-1]:
        clean(f.filename)
        require(
            f.file_size == manifest["files"][f.filename]["size"],
            "The backup index does not match its entries.",
        )
    return manifest


def verify(file):
    with zipfile.ZipFile(file) as z:
        manifest = entry_list(z)
        for name, expected in manifest["files"].items():
            with z.open(name) as src:
                require(
                    transfer(src, expected=expected["size"]) == expected,
                    "A backup entry failed checksum verification.",
                )
        return dict(
            created=manifest["created"],
            entries=len(manifest["files"]),
            size=file.stat().st_size,
            sha256=digest(file),
            **(
                {"project": ident(manifest["project"])} if "project" in manifest else {}
            ),
        )


def create(root, inbox, out, progress=None, project=None, *, relink=False):
    """Caller holds the writer lock and has drained the worker and pending writes."""
    root = root.absolute()
    inbox = inbox.absolute()
    out = out.absolute()
    require(
        root.resolve() == root
        and inbox.resolve() == inbox
        and out.resolve() == out
        and not out.exists()
        and out.parent.is_dir()
        and out.suffix.lower() == ".zip",
        "Choose an unused backup ZIP in an existing folder.",
    )
    if project is not None:
        db = safe(root, "production.sqlite3", file=True)
        estimate = db.stat().st_size + sum(
            p.stat().st_size for p in root.glob("production.sqlite3-wal")
        )
        require(
            shutil.disk_usage(out.parent).free >= estimate * 3 + FREE_RESERVE,
            "Allow space for the isolated project database.",
        )
        with TemporaryDirectory(dir=out.parent, prefix=".project-") as tmp:
            copy = Path(tmp) / "production.sqlite3"
            jobs = project_copy(db, copy, project)
            items, budget = catalog(
                root, inbox, database_copy=copy, review_jobs=jobs, relink=relink
            )
            return write_archive(out, items, budget, progress, project)
    return write_archive(out, *catalog(root, inbox, relink=relink), progress, None)


def write_archive(out, items, budget, progress, project):
    require(
        shutil.disk_usage(out.parent).free >= budget + FREE_RESERVE,
        "Free space for this private backup or select a larger disk.",
    )
    manifest = dict(format="restoration-studio/1", created=now(), files={})
    if project is not None:
        manifest["project"] = project
    with TemporaryDirectory(dir=out.parent, prefix=".studio-") as tmp:
        stage = Path(tmp) / "snapshot.partial"
        with zipfile.ZipFile(stage, "x", allowZip64=True) as z:
            for i, (name, (f, signature)) in enumerate(items.items()):
                if progress and i % 16 == 0:
                    progress(i, len(items))
                if database(name):
                    backup_db(f, Path(tmp) / str(i))
                    f = Path(tmp) / str(i)
                with (
                    f.open("rb") as src,
                    z.open(name, mode="w", force_zip64=True) as dst,
                ):
                    data = transfer(src, dst, expected=f.stat().st_size)
                require(
                    not signature or data["sha"] == signature,
                    "A verified item changed. Reconnect the original before backing up.",
                )
                manifest["files"][name] = data
            z.writestr(INDEX, encode(manifest).encode("utf8"))
        if progress:
            progress(len(items), len(items))
        proof = verify(stage)
        # A hard link is created only long enough for a no-replace promotion.
        # The hidden staging name disappears before this call returns.
        if os.name == "nt":
            stage.rename(out)
        else:
            os.link(stage, out)
            stage.unlink()
    return proof


def restore(bundle, dest, expected):
    dest = dest.absolute()
    require(
        dest.resolve() == dest and not dest.exists() and dest.parent.is_dir(),
        "Restore to a new folder with an existing parent. Live workspaces are never overwritten.",
    )
    require(
        bundle.is_file() and expected and digest(bundle) == expected.lower(),
        "Supply the recorded SHA-256 of your own complete backup.",
    )
    with zipfile.ZipFile(bundle) as z:
        manifest = entry_list(z)
        total = sum(v["size"] for v in manifest["files"].values())
        require(
            shutil.disk_usage(dest.parent).free >= total + FREE_RESERVE,
            "Choose a larger restore volume.",
        )
        with TemporaryDirectory(dir=dest.parent, prefix=".restore-") as area:
            root = Path(area) / "work"
            root.mkdir()
            for name, data in manifest["files"].items():
                path = safe(root, *clean(name))
                path.parent.mkdir(exist_ok=True, parents=True)
                with z.open(name) as src, path.open("xb") as dst:
                    require(
                        transfer(src, dst, expected=data["size"]) == data,
                        "Restore readback failed.",
                    )
            for key in (
                "assets",
                "editions",
                "attempts",
                "reviews",
                "inbox",
                "receiving",
            ):
                (root / key).mkdir(exist_ok=True)
            proof = check_contents(root)
            require(
                not dest.exists(),
                "Restore destination was created by another operation.",
            )
            root.rename(dest)
    return proof
