"""A portable release contains only approved deliverables and a technical manifest."""

from __future__ import annotations

import asyncio
import hashlib
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from . import master
from .core import MIB, encode, fingerprint, master_digest, require


def manifest(result):
    """Build via an allowlist. Never export source paths, notes or the decision ledger."""
    goal = result["goal"]
    names = ["master.mkv"]
    if goal in ("english", "dub"):
        names.append("english.srt")
        if result["english"].get("assAvailable") is not False:
            names.append("english.ass")
    clock = result["clock"]
    return dict(
        **({"omittedASS": "timing"} if "english.srt" in names and "english.ass" not in names else {}),
        format="restoration-studio-delivery-v1",
        goal=goal,
        frames=clock["frames"],
        fps=clock["fps"],
        originalSamples=clock["audioSamples"],
        sampleRate=clock["audioRate"],
        englishCues=result["subtitles"],
        files={
            name: dict(
                bytes=result["files"][name]["size"],
                sha256=result["files"][name]["sha"],
            )
            for name in names
        },
    )


def authorize(ep, results, job, expected):
    signed = ep["signatures"].get("release")
    result = results.get("master")
    require(
        signed
        and result
        and job == ep["versions"].get("master")
        and signed.get("digest") == master_digest(ep)
        and signed.get("rightsConfirmed") is True
        and signed.get("tracksChecked") is True
        and result.get("passed") is True
        and result.get("decisions") == master.signed_inputs(ep)
        and result.get("goal") == master.intent(ep["draft"])
        and signed["verification"] == result["files"]["verification.json"]["sha"]
        and signed["file"]
        == result["masterSha256"]
        == result["files"]["master.mkv"]["sha"]
        and result["masterBytes"] == result["files"]["master.mkv"]["size"],
        "Return to Delivery and approve the current verified master first.",
    )
    master.verify_plan(ep, results)
    if master.wants_text(ep["draft"]):
        omitted = result["english"].get("assAvailable") is False
        if omitted:
            require(
                not ep["draft"].get("styled")
                and result["english"].get("ass") is None
                and "english.ass" not in result["files"]
                and results["language"].get("assAvailable") is False,
                "The approved subtitle formats changed.",
            )
        for ext in (("srt",) if omitted else ("srt", "ass")):
            require(
                result["english"][ext] == result["files"]["english." + ext]["sha"],
                "The English sidecars differ from the verified edition.",
            )
    document = manifest(result)
    require(fingerprint(document) == expected, "Reopen the latest delivery package.")
    return document


class _Sink:
    """Non-seekable ZIP writer. Drain after each chunk to bound memory."""

    def __init__(self):
        self.chunks = []

    def write(self, data):
        self.chunks.append(data)
        return len(data)

    def flush(self):
        pass

    async def drain(self, send):
        data = b"".join(self.chunks)
        self.chunks.clear()
        if data:
            await send(data)


async def stream(document, paths, send, check):
    """Verify each stream a second time. On interruption never send the central directory."""
    sink = _Sink()
    check()
    with ZipFile(sink, "w", compression=ZIP_STORED, allowZip64=True) as archive:
        archive.writestr(ZipInfo("manifest.json"), encode(document).encode("utf-8"))
        for name, entry in document["files"].items():
            info = ZipInfo(name)
            info.file_size = entry["bytes"]
            total = 0
            sha = hashlib.sha256()
            with paths[name].open("rb") as src, archive.open(info, "w") as target:
                while data := await asyncio.to_thread(src.read, MIB):
                    total += len(data)
                    require(total <= entry["bytes"], "Delivery size changed.")
                    if total // (16 * MIB) != (total - len(data)) // (16 * MIB):
                        check()
                    sha.update(data)
                    target.write(data)
                    await sink.drain(send)
            require(
                total == entry["bytes"] and sha.hexdigest() == entry["sha256"],
                "The edition changed during transfer. Verify it again.",
            )
            check()
    check()
    await sink.drain(send)
