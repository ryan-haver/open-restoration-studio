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


async def serialized_io(operation, *args):
    """Keep the caller's upload lock until the file handle closes, even on disconnect."""
    task = asyncio.create_task(asyncio.to_thread(operation, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Cancelling to_thread leaves a running worker. A second cancellation
        # must not release the upload lock to a competing discard or finish.
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not task.cancelled():
            task.exception()
        raise


def identity_for(actor, episode, rev, name, total, manifest):
    return fingerprint(["source-blocks-v1", actor, episode, rev, name, total, manifest])


def stale_copy(root, actor, episode, rev, name, total, manifest):
    """Find a previous revision of this exact upload, including pre-upgrade partials."""
    with os.scandir(safe(root, "receiving")) as entries:
        files = {item.name for item in entries if item.name.endswith(".upload")}
    if files:
        for previous in range(rev - 1, 0, -1):
            filename = identity_for(actor, episode, previous, name, total, manifest) + ".upload"
            if filename in files:
                path = safe(root, "receiving", filename, file=True)
                return dict(revision=previous, bytes=path.stat().st_size)
    return None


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
    actor = CURRENT.get()
    identity = identity_for(actor, episode, rev, name, total, manifest)
    key = identity[:32]
    current = store.get(episode)
    if store.sql("SELECT 1 FROM assets WHERE id=? AND episode=?", key, episode).fetchone():
        require(
            current["draft"]["source"] == key and current["rev"] == rev + 1,
            "That copy finished earlier. Reload to check the current episode.",
        )
        return dict(complete=True, offset=total, rev=current["rev"])

    partial = safe(store.root, "receiving", identity + ".upload")
    dest = safe(store.root, "assets", key + ext)
    candidate = dest.exists()
    exists = partial.exists()
    if exists:
        safe(store.root, "receiving", partial.name, file=True)
    if operation == "discard":
        # Only the exact actor/file/revision-bound partial can be removed.
        # A verified asset between rename and commit is never disposable here.
        require(not candidate, "Finish verification of the existing copy.")
        require(rev <= current["rev"], "Reload the episode before discarding a copy.")
        partial.unlink(missing_ok=True)
        return dict(offset=0)

    store.get(episode, rev)
    if candidate:
        safe(store.root, "assets", dest.name, file=True)
    path = dest if candidate else partial
    length = path.stat().st_size if candidate or exists else 0
    offset = length if length == total else (length // BLOCK) * BLOCK
    if operation == "status":
        result = dict(offset=min(offset, total))
        if candidate:
            require(length == total, "The placed source has changed. Ask the operator to inspect it.")
            result["verifyOnly"] = True
        elif exists and not offset:
            result["partial"] = True
        if rev > 1 and not candidate:
            stale = await serialized_io(stale_copy, store.root, actor, episode, rev, name, total, manifest)
            if stale:
                result["stale"] = stale
        try:
            space(store.root, max(0, total - offset))
        except Problem as exc:
            result["blocked"] = str(exc)
        if length > total:
            result["blocked"] = "The partial copy exceeds the source size. Discard it to restart."
        return result
    require(length <= total, "Restart this transfer.")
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
        store.get(episode, rev)
        written = await serialized_io(append, partial, start, data, total)
        return dict(offset=written if written == total else (written // BLOCK) * BLOCK)

    require(operation == "finish" and length == total, "Resume the incomplete transfer.")
    space(store.root)
    digest = await serialized_io(verify, path, ext, total, manifest)
    store.get(episode, rev)
    if path == partial:
        partial.rename(dest)
    result = store.asset(episode, rev, dict(
        id=key, episode=episode, name=name, role="source", size=total,
        sha=digest, file=dest.name,
    ))
    return dict(complete=True, offset=total, rev=result["rev"])
