"""Verify an approved Restoration Studio ZIP offline, without extracting any files."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import BadZipFile, ZIP_STORED, ZipFile

HASH = re.compile(r"[0-9a-f]{64}")
MAX_ITEM = 256 * 1024**3


def expect(test, reason):
    if not test:
        raise ValueError(reason)


def verify(path, expected):
    expected = expected.lower()
    expect(
        HASH.fullmatch(expected), "Use the 64-character manifest SHA-256 from Delivery."
    )
    with ZipFile(path, "r") as archive:
        names = archive.namelist()
        expect(
            len(names) == len(set(names))
            and set(names)
            in (
                {"manifest.json", "master.mkv"},
                {"manifest.json", "master.mkv", "english.srt", "english.ass"},
                {"manifest.json", "master.mkv", "english.srt"},
            ),
            "Unexpected, duplicate or missing package entries.",
        )
        for entry in archive.infolist():
            expect(
                entry.compress_type == ZIP_STORED
                and entry.compress_size == entry.file_size
                and 0 < entry.file_size <= MAX_ITEM
                and entry.filename == entry.orig_filename
                and not entry.flag_bits & 1,
                "Unrecognized package format or size.",
            )
        expect(
            archive.getinfo("manifest.json").file_size <= 8192, "Manifest too large."
        )
        raw = archive.read("manifest.json")
        expect(
            hashlib.sha256(raw).hexdigest() == expected,
            "Manifest fingerprint mismatch.",
        )
        doc = json.loads(raw)
        expect(
            type(doc) is dict
            and doc.get("format") == "restoration-studio-delivery-v1"
            and doc.get("goal") in ("picture", "english", "dub")
            and type(doc.get("files")) is dict
            and set(doc["files"]) == set(names) - {"manifest.json"}
            and (doc["goal"] == "picture") == ("english.srt" not in names)
            and (doc.get("omittedASS") == "timing")
            == ("english.srt" in names and "english.ass" not in names),
            "Manifest and package do not agree.",
        )
        for name, item in doc["files"].items():
            expect(
                type(item) is dict
                and type(item.get("bytes")) is int
                and archive.getinfo(name).file_size == item["bytes"],
                f"Unexpected size for {name}.",
            )
            with archive.open(name) as data:
                sha = hashlib.sha256()
                length = 0
                while block := data.read(1024 * 1024):
                    length += len(block)
                    sha.update(block)
            expect(
                length == item["bytes"] and sha.hexdigest() == item.get("sha256"),
                f"Content mismatch for {name}.",
            )
    return doc


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument(
        "--manifest-sha256",
        required=True,
        help="Digest saved separately from the approved Delivery screen.",
    )
    args = p.parse_args()
    try:
        receipt = verify(args.archive, args.manifest_sha256)
    except (BadZipFile, OSError, ValueError, RuntimeError, EOFError) as error:
        p.exit(1, f"Verification failed. {error}\n")
    print(json.dumps(dict(verified=True, manifest=receipt), sort_keys=True))


if __name__ == "__main__":
    main()
