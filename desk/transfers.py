"""Verified, restartable source copies, serialized by the workspace upload lock."""
import asyncio
import hashlib
import os
import re

from studio_access import CURRENT

from .core import MAX_FILE, MIB, Problem, fingerprint, require, safe, space
from .intake import checksum, definition

BLOCK = 8 * MIB


def verify(path, ext, size, manifest):
    content = hashlib.sha256()
    inventory = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(BLOCK):
            checksum(content, block, ext)
            inventory.update(hashlib.sha256(block).digest())
        require(
            source.tell() == size and inventory.hexdigest() == manifest,
            "The copied blocks differ from your file. Restart this transfer.",
        )
    return content.hexdigest()


def append(path, offset, data, total):
    # Never advance past a short tail left by a crash.
    with path.open("r+b" if path.exists() else "xb") as stream:
        length = stream.seek(0, os.SEEK_END)
        require(length <= total, "Restart this transfer.")
        if offset + len(data) <= length:
            stream.seek(offset)
            require(stream.read(len(data)) == data, "Block differs. Restart this transfer.")
            return length
        require(offset <= length < offset + len(data), "Resume at the last complete block.")
        stream.seek(offset)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
        return stream.tell()


async def transfer(request, store, episode, rev):
    query = request.query
    name = query["name"]
    ext = definition("source", name)
    manifest = query["manifest"]
    total = int(query["size"])
    operation = query["transfer"]
    require(
        rev > 0 and 0 < total <= MAX_FILE and re.fullmatch("[0-9a-f]{64}", manifest)
        and not request.headers.get("Content-Encoding"),
        "Check the source size and block manifest.",
    )
    identity = fingerprint([
        "source-blocks-v1", CURRENT.get(), episode, rev, name, total, manifest
    ])
    key = identity[:32]
    current = store.get(episode)
    if store.sql("SELECT 1 FROM assets WHERE id=? AND episode=?", key, episode).fetchone():
        require(
            current["draft"]["source"] == key and current["rev"] == rev + 1,
            "That copy finished earlier. Reload to check the current episode.",
        )
        return dict(complete=True, offset=total, rev=current["rev"])

    store.get(episode, rev)
    partial = safe(store.root, "receiving", identity + ".upload")
    dest = safe(store.root, "assets", key + ext)
    # A crash between rename and commit leaves an unregistered candidate.
    path = dest if dest.exists() else partial
    length = path.stat().st_size if path.exists() else 0
    offset = length if length == total else (length // BLOCK) * BLOCK
    if operation == "discard":
        require(path == partial, "Finish verification of the existing copy.")
        partial.unlink(missing_ok=True)
        return dict(offset=0)
    require(length <= total, "Restart this transfer.")
    if operation == "status":
        space(store.root, total - offset)
        return dict(offset=offset)
    if operation == "block":
        start = int(query["offset"])
        count = min(BLOCK, total - start)
        require(
            path == partial and 0 <= start <= offset and start % BLOCK == 0
            and count > 0 and request.content_length == count,
            "Check the transfer position and resume from the last saved block.",
        )
        space(store.root, count if start == offset else 0)
        try:
            data = await request.content.readexactly(count)
        except asyncio.IncompleteReadError as exc:
            raise Problem("Choose the same file to resume the copy.") from exc
        require(hashlib.sha256(data).hexdigest() == query["sha"], "Block failed verification.")
        written = append(partial, start, data, total)
        return dict(offset=written if written == total else (written // BLOCK) * BLOCK)

    require(operation == "finish" and length == total, "Resume the incomplete transfer.")
    digest = await asyncio.to_thread(verify, path, ext, total, manifest)
    store.get(episode, rev)
    if path == partial:
        partial.rename(dest)
    result = store.asset(episode, rev, dict(
        id=key, episode=episode, name=name, role="source", size=total,
        sha=digest, file=dest.name,
    ))
    return dict(complete=True, offset=total, rev=result["rev"])
