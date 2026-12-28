"""Back up or verify the production desk. Restore only to a new directory."""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desk import backup
from desk.core import Problem, ownership, require


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="operation", required=True)
    save = actions.add_parser("create", help="Use with the desk stopped")
    save.add_argument("--production-root", type=Path, required=True)
    save.add_argument("--inbox", type=Path)
    save.add_argument(
        "--relink",
        action="store_true",
        help="Find uniquely matching renamed sources in the inbox",
    )
    save.add_argument("--project", help="Archive one project ID for isolated restore")
    save.add_argument("--bundle", type=Path, required=True)
    check = actions.add_parser("verify")
    check.add_argument("--bundle", type=Path, required=True)
    restore = actions.add_parser(
        "restore", help="Restore an operator-verified archive to a new directory"
    )
    restore.add_argument("--bundle", type=Path, required=True)
    restore.add_argument("--target", type=Path, required=True)
    restore.add_argument("--sha256", required=True)
    a = p.parse_args()
    f = a.bundle.absolute()
    if a.operation == "create":
        root = a.production_root.absolute()
        require(
            (root / "production.sqlite3").is_file() and root.resolve() == root,
            "Choose an existing production workspace.",
        )
        with ownership(root):
            proof = backup.create(
                root,
                (a.inbox or root / "inbox").absolute(),
                f,
                project=a.project,
                relink=a.relink,
            )
    elif a.operation == "verify":
        proof = backup.verify(f)
    else:
        proof = backup.restore(f, a.target.absolute(), a.sha256)
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
        zipfile.BadZipFile,
    ) as exc:
        sys.exit(
            str(exc)
            if isinstance(exc, Problem)
            else "Snapshot failed. Check the bundle, available space and input paths."
        )
