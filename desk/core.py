"""Shared value types. No optional providers, network access or GPU imports."""

from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import uuid

APP = Path(__file__).resolve().parents[1]
MODES = ("manual", "assisted", "automated")
STAGES = (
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
)
SOURCE_EXT = {
    ".mkv",
    ".mov",
    ".mp4",
    ".avi",
    ".m4v",
    ".webm",
    ".mpg",
    ".mpeg",
    ".ts",
    ".m2ts",
    ".iso",
}
EXTENSIONS = {
    "source": SOURCE_EXT,
    "correction": SOURCE_EXT - {".iso"},
    "english": {".srt"},
    "effects": {".wav", ".flac"},
    "take": {".wav", ".flac", ".ogg", ".m4a", ".mp3", ".webm"},
}
MIB = 1048576
FREE_RESERVE = 512 * MIB
MAX_FILE = 256 * 1024 * MIB
MAX_TEXT = 2 * MIB
MAX_WORK = 512 * 1024 * MIB


class Problem(ValueError):
    """Safe to display. Never include machine paths, model output or source text."""


class Conflict(Problem):
    """The selected work has changed."""


def require(condition, advice):
    if not condition:
        raise Problem(advice)


def mix_samples(clock):
    """48 kHz samples from file zero through the rational picture end."""
    if "endTime" in clock:
        return round(Fraction(*clock["endTime"]) * 48000)
    return clock["end"] * 48  # Legacy millisecond-only clock


def code():
    return uuid.uuid4().hex


def ident(value):
    require(
        isinstance(value, str) and re.fullmatch("[0-9a-f]{32}", value),
        "Choose a valid item.",
    )
    return value


def text(value, limit=100, *, blank=False, lines=False):
    require(isinstance(value, str), "Type text in this field.")
    if lines:
        value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = value.strip()
    require(
        (value or blank)
        and len(value) <= limit
        and not any(
            (ord(c) < 32 and not (lines and c == "\n")) or 0xD800 <= ord(c) <= 0xDFFF
            for c in value
        ),
        "Check for an empty, long or invalid entry.",
    )
    return value


def number(value, lo, hi):
    require(
        type(value) is int and lo <= value <= hi,
        f"Choose a whole number from {lo} to {hi}.",
    )
    return value


def one(value, options):
    require(isinstance(value, str) and value in options, "Choose an available option.")
    return value


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def encode(o):
    return json.dumps(
        o, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )


def fingerprint(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def space(path, needed=0):
    free = shutil.disk_usage(path).free
    require(
        0 <= needed <= MAX_WORK and free >= needed + FREE_RESERVE,
        f"Free at least {math.ceil((needed + FREE_RESERVE) / MIB):,} MiB or choose a smaller job.",
    )
    return free - FREE_RESERVE


def safe(root, *pieces, file=False):
    """Paths are constructed from server identifiers. Refuse linked children too."""
    p = root
    for part in pieces:
        require(
            isinstance(part, str)
            and part not in ("", ".", "..")
            and not re.search(r"[\\/:\x00]", part),
            "Unexpected file name.",
        )
        p = p / part
        require(
            not p.is_symlink() and not p.is_junction(),
            "Use original files and folders, without links.",
        )
    require(
        p.resolve() == p and p.is_relative_to(root),
        "Use a local workspace without redirects.",
    )
    if file:
        require(
            p.is_file() and p.stat().st_nlink == 1,
            "The file is missing or linked. Reconnect a separate original.",
        )
    return p


def atomic(path, data):
    tmp = path.with_name(code() + ".part")
    with tmp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    import time

    for attempt in range(12):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if os.name != "nt" or attempt == 11:
                raise
            time.sleep(0.008 * (attempt + 1))


def record(path, data):
    atomic(path, encode(data).encode())


def read(path):
    return json.loads(path.read_bytes())


@contextmanager
def ownership(root, name=".writer"):
    lock = safe(root, name)
    with lock.open("a+b") as f:
        if not f.tell():
            f.write(b"1")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise Problem(
                "This workspace or device is in use. Stop the other writer first."
            ) from e
        yield


def require_file(path, expected):
    require(
        path.is_file() and digest(path) == expected,
        "A working file changed. Return to its verified original.",
    )


def master_digest(ep):
    return fingerprint(
        {
            "draft": ep["draft"],
            "versions": ep["versions"],
            "decisions": {k: v for k, v in ep["signatures"].items() if k != "release"},
        }
    )


def current(ep, kind):
    require(kind in ep["versions"], "Complete the preceding step first.")
    return ep["versions"][kind]
