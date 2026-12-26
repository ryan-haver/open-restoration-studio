"""Copy only catalogued playback material to a new portable Studio library."""

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import Project, check, file_hash, media_mounts, safe_file


def package(library, outputs, destination):
    library = library.resolve(strict=True)
    outputs = outputs.resolve(strict=True)
    destination = destination.resolve()
    roots = media_mounts(library, outputs)
    project = Project(library, roots, verify=True)
    manifest = library / "catalog.json"
    info = json.loads(manifest.read_bytes())
    check(not destination.exists(), "Use a fresh, empty destination name")
    for mount in [library, *roots.values()]:
        check(
            not destination.is_relative_to(mount.resolve()),
            "Keep the export separate from its inputs",
        )
    portable = media_mounts(library, destination / "sources")
    if (library / "sources").is_dir():
        portable = {k: destination / p.relative_to(library) for k, p in roots.items()}
    files = {}
    for key, (slot, name, sha) in info["movies"].items():
        base = destination if slot == "library" else portable[slot]
        files[base / name] = (project.movies[key], sha)
    for key, table in info.get("plates", {}).items():
        slot = table["slot"]
        check(
            key in project.plates,
            "An inspection set is missing. Reconnect the original plate mount.",
        )
        for name, sha in table["digests"].items():
            files[portable[slot] / name] = (
                safe_file(roots[slot], name, (".png", ".webp")),
                sha,
            )
    check(
        all(p.resolve().is_relative_to(destination) for p in files),
        "Asset outside portable volume",
    )
    required = (
        sum(f.stat().st_size for f, _ in files.values()) + manifest.stat().st_size
    )
    check(
        shutil.disk_usage(destination.parent).free > required + 10_000_000,
        "Insufficient destination space",
    )
    destination.mkdir()
    for dest, (src, sha) in files.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with src.open("rb") as reader, dest.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
        check(file_hash(dest) == sha, "Copy changed. Keep the previous library.")
    check(file_hash(manifest) == project.revision, "Catalog changed during packaging")
    with (destination / "catalog.json").open("xb") as target:
        target.write(manifest.read_bytes())
    result = Project(
        destination, media_mounts(destination, destination / "sources"), verify=True
    )
    check(project.revision == result.revision, "Wrong catalog revision")
    return len(files), required


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("outputs", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    count, size = package(args.library, args.outputs, args.destination)
    print(
        f"Verified {count} media files plus the catalog, {size:,} bytes. No notes or recordings included."
    )
