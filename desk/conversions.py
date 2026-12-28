"""Local, unapproved derivatives of one approved Studio release."""
import asyncio
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile
import shutil

from . import handoff
from .core import MIB, fingerprint, ident, read, record, require, require_file, safe, space

KINDS = tuple("export_" + name for name in (
    "preservation", "screening", "editing", "dnxhr", "mxf", "frames",
))


def approved(ep, results):
    require("master" in results, "Approve the current master first.")
    expected = fingerprint(handoff.manifest(results["master"]))
    return handoff.authorize(ep, results, ep["versions"]["master"], expected)


async def stream(path, expected, send, current):
    """Stop a download when the source release or derivative changes."""
    remaining = expected["size"]
    digest = sha256()
    with path.open("rb") as source:
        while remaining:
            block = await asyncio.to_thread(source.read, min(remaining, MIB))
            require(block, "Incomplete derivative.")
            remaining -= len(block)
            digest.update(block)
            current()
            if not remaining:
                require(not source.read(1) and digest.hexdigest() == expected["sha"],
                        "Derivative changed during download.")
            await send(block)


def clean_stage(root, job):
    """Called only after the runner has confirmed exit of this exact worker tree."""
    if job["kind"] not in KINDS:
        return
    attempt = safe(root, "attempts", ident(job["id"]))
    spec = read(safe(attempt, "input.json", file=True))
    require(all(spec[key] == job[key] for key in ("id", "kind", "lease")),
            "Preserve staging files for operator review.")
    scratch = safe(attempt, "convert-" + ident(job["lease"]))
    if scratch.is_dir():
        shutil.rmtree(scratch)
    # Only an unpublished output can still be under this attempt.
    output = safe(attempt, "output")
    for name in ("derivative.zip", "conversion.json"):
        candidate = safe(output, name)
        if candidate.exists():
            safe(output, name, file=True).unlink()


def convert(spec, out, report):
    from tools.export_profile import export

    ep = spec["episode"]
    document = approved(ep, spec["results"])
    expected = fingerprint(document)
    profile = spec["kind"].removeprefix("export_")
    original = safe(Path(spec["root"]), "editions", ep["versions"]["master"])
    require_file(safe(original, "verification.json", file=True),
                 ep["signatures"]["release"]["verification"])
    report("Checking approved files", 5)
    tmp = safe(out.parent, "convert-" + ident(spec["lease"]))
    tmp.mkdir()
    try:
        source = tmp / "source"
        source.mkdir()
        space(source, sum(item["bytes"] for item in document["files"].values()))
        for name in document["files"]:
            shutil.copyfile(safe(original, name, file=True), source / name)
        record(source / "manifest.json", document)
        report("Converting and decoding " + profile, 18)
        target = tmp / "converted"
        receipt = export(source, expected, target, profile)
        report("Packaging checked outputs", 75)
        space(out, sum(p.stat().st_size + 512 for p in target.iterdir()))
        archive = out / "derivative.zip"
        record(out / "conversion.json", receipt)
        checks = dict(receipt["files"])
        checks["conversion.json"] = fingerprint(receipt)
        with ZipFile(archive, "x", compression=ZIP_STORED, allowZip64=True) as bundle:
            for name in checks:
                bundle.write(safe(target, name, file=True), name)
        report("Reading back archive", 90)
        with ZipFile(archive) as bundle:
            require(bundle.namelist() == list(checks), "Unexpected converted files.")
            for name, expected_hash in checks.items():
                h = sha256()
                with bundle.open(name) as member:
                    while block := member.read(MIB):
                        h.update(block)
                require(h.hexdigest() == expected_hash, "Converted file failed readback.")
    finally:
        shutil.rmtree(tmp)
    return dict(profile=profile, approved=False, encoder=receipt["encoder"],
                manifest=expected, master=ep["versions"]["master"], entries=len(checks))
