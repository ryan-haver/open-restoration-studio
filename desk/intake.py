"""Streaming intake and a shallow, explicitly mounted, read-only inbox."""

from __future__ import annotations
import asyncio
import hashlib
import os
from pathlib import Path
import re

from .core import (
    EXTENSIONS,
    MAX_FILE,
    MAX_TEXT,
    MIB,
    Problem,
    code,
    fingerprint,
    ident,
    one,
    require,
    safe,
    space,
    text,
)


def definition(role, name):
    role = one(role, EXTENSIONS)
    name = text(name, 205)
    require(
        not re.search(r"[\\/:\x00-\x1f]", name) and Path(name).name == name,
        "Use a plain file name.",
    )
    ext = Path(name).suffix.lower()
    require(
        ext in EXTENSIONS[role], "Choose a supported local media file for this role."
    )
    return ext


def descr(entry):
    st = entry.stat()
    return {
        "id": fingerprint([entry.name, st.st_size, st.st_mtime_ns])[:32],
        "name": entry.name,
        "size": st.st_size,
    }


def inventory(inbox):
    require(inbox.is_dir(), "Reconnect the configured inbox.")
    files = []
    for item in inbox.iterdir():
        if item.suffix.lower() not in EXTENSIONS["source"]:
            continue
        try:
            safe(inbox, item.name, file=True)
            definition("source", item.name)
            files.append(descr(item))
        except (OSError, Problem):
            continue
        require(len(files) <= 1000, "Select an inbox of up to 1,000 movies or discs.")
    return sorted(files, key=lambda item: item["name"].casefold())


def checksum(handle, data, ext):
    handle.update(data)
    if ext == ".iso":
        # DVD pack + PES header. A scrambled program requires a clear source.
        for pos in range(0, len(data) - 20, 2048):
            if (
                data[pos : pos + 4] == b"\x00\x00\x01\xba"
                and data[pos + 14 : pos + 17] == b"\x00\x00\x01"
                and data[pos + 17] in (0xBD, *range(0xC0, 0xF0))
                and data[pos + 20] & 0x30
            ):
                raise Problem(
                    "This disc contains a scrambled stream. Choose an authorized, unencrypted program."
                )


def pick(inbox, ref, episode, entries=None):
    if entries is None:
        entries = {entry["id"]: entry for entry in inventory(inbox)}
    item = entries.get(ident(ref))
    require(
        item and 0 < item["size"] <= MAX_FILE,
        "Reconnect the original or select a smaller local file.",
    )
    path = safe(inbox, item["name"], file=True)
    require(descr(path) == item, "The selected file changed. Refresh the inbox.")
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(4 * MIB):
            checksum(h, block, path.suffix.lower())
    require(descr(path) == item, "This file changed while being read. Select it again.")
    return dict(
        id=code(),
        role="source",
        episode=episode,
        name=item["name"],
        size=item["size"],
        sha=h.hexdigest(),
        file=path.name,
        inbox=True,
    )


async def stream(request, store, episode, rev, role):
    name = request.query.get("name", "")
    ext = definition(role, name)
    limit = {"english": MAX_TEXT, "take": 128 * MIB, "effects": 4096 * MIB}.get(
        role, MAX_FILE
    )
    size = request.content_length
    require(
        size and 0 < size <= limit and not request.headers.get("Content-Encoding"),
        "Choose a file with a known length within the upload limit.",
    )
    space(store.root, size)
    key = code()
    dest = safe(store.root, "assets", key + ext)
    temp = safe(store.root, "receiving", key + ".part")
    h = hashlib.sha256()
    size_in = 0
    try:
        with temp.open("xb") as f:
            while size_in < size:
                data = await request.content.readexactly(min(size - size_in, 2 * MIB))
                require(
                    bool(data), "The transfer ended early. Retry with the original."
                )
                space(store.root, len(data))
                await asyncio.to_thread(checksum, h, data, ext)
                await asyncio.to_thread(f.write, data)
                size_in += len(data)
            await asyncio.to_thread(f.flush)
            await asyncio.to_thread(os.fsync, f.fileno())
        require(size_in == size, "The source changed during upload. Retry.")
        store.get(episode, rev)
        temp.rename(dest)
        try:
            saved = store.asset(
                episode,
                rev,
                dict(
                    id=key,
                    role=role,
                    episode=episode,
                    name=name,
                    size=size,
                    sha=h.hexdigest(),
                    file=dest.name,
                ),
            )
            return {"rev": saved["rev"], "asset": key}
        except Exception:
            dest.unlink(missing_ok=True)
            raise
    except asyncio.IncompleteReadError as exc:
        raise Problem(
            "The upload stopped early. Retry with the original file."
        ) from exc
    finally:
        temp.unlink(missing_ok=True)
