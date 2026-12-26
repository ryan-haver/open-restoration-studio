"""Check BuildKit's single-platform OCI export, including embedded SPDX and provenance."""

import argparse
import json
import re
from hashlib import file_digest
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inspect(root, role, commit, base):
    def blob(entry, read=True):
        name = entry["digest"]
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", name), "Invalid OCI descriptor")
        path = root / "blobs" / "sha256" / name[7:]
        with path.open("rb") as stream:
            require(
                path.stat().st_size == entry["size"]
                and file_digest(stream, "sha256").hexdigest() == name[7:],
                "OCI blob differs",
            )
        if read:
            return json.loads(path.read_bytes())

    index = json.loads((root / "index.json").read_bytes())
    if len(index["manifests"]) == 1:
        index = blob(index["manifests"][0])
    (platform,) = [
        entry
        for entry in index["manifests"]
        if entry.get("platform", {}).get("architecture") == "amd64"
        and entry["platform"]["os"] == "linux"
    ]
    digest = platform["digest"]
    image = blob(platform)
    config = blob(image["config"])
    for layer in image["layers"]:
        blob(layer, False)
    labels = config["config"]["Labels"]
    require(
        config["config"]["User"] == "10001:10001"
        and labels["org.opencontainers.image.revision"] == commit
        and labels["org.opencontainers.image.base.name"] == base
        and (labels.get("restoration-studio.local/role") == "projects")
        == (role == "projects"),
        "Unexpected runtime identity",
    )
    (attestation,) = [
        entry
        for entry in index["manifests"]
        if entry.get("annotations", {}).get("vnd.docker.reference.digest") == digest
    ]
    evidence = {}
    for layer in blob(attestation)["layers"]:
        statement = blob(layer)
        require(
            statement["subject"]
            and all(s["digest"]["sha256"] == digest[7:] for s in statement["subject"]),
            "Evidence belongs to another image",
        )
        predicate = statement["predicateType"]
        if predicate == "https://spdx.dev/Document":
            sbom = statement["predicate"]
            packages = {p["name"].lower() for p in sbom["packages"]}
            require(
                "aiohttp" in packages
                and (role != "projects" or {"ffmpeg", "tini", "numpy"} <= packages),
                "Missing runtime packages in SPDX inventory",
            )
            evidence["spdx"] = sbom
        if predicate.startswith("https://slsa.dev/provenance/"):
            evidence["provenance"] = statement
    require(set(evidence) == {"spdx", "provenance"}, "Incomplete build evidence")
    return {
        "role": role,
        "commit": commit,
        "base": base,
        "digest": digest,
        "config": image["config"]["digest"],
        "tag": f"studio-{role}:{commit}",
    }, evidence


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("layout", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("role", choices=("studio", "projects"))
    p.add_argument("commit")
    p.add_argument("base")
    a = p.parse_args()
    info, proof = inspect(a.layout, a.role, a.commit, a.base)
    for suffix, obj in {
        "json": info,
        "spdx.json": proof["spdx"],
        "provenance.json": proof["provenance"],
    }.items():
        with (a.destination / (a.role + "." + suffix)).open("x") as out:
            json.dump(obj, out, sort_keys=True)
    print(json.dumps(info))
