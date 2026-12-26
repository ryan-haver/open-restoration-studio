"""Render or check a single-writer local Studio release. Never deploy or change a tag."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
SHA = r"sha256:[0-9a-f]{64}"
IMAGE = r"restoration-studio(?:-[a-z0-9-]+)?:latest"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def with_inbox(text, claim):
    """Attach one existing media claim to Projects. Never create or own the inbox."""
    require(
        isinstance(claim, str) and len(claim) <= 253
        and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in claim.split("."))
        and claim != "restoration-production",
        "Choose a valid existing inbox claim distinct from production.",
    )
    for marker, extra in (
        ("          volumeMounts:", '          args: ["--inbox", "/studio/inbox"]\n'
         '          volumeMounts:\n'
         '            - name: inbox\n'
         '              mountPath: /studio/inbox\n'
         '              readOnly: true'),
        ("      volumes:", '      volumes:\n'
         '        - name: inbox\n'
         '          persistentVolumeClaim:\n'
         f'            claimName: "{claim}"\n'
         '            readOnly: true'),
    ):
        require(text.count(marker) == 1, "Unexpected Projects volume layout")
        text = text.replace(marker, extra)
    return text


def verify_inbox(spec, expected):
    volumes = [
        v for v in spec.get("volumes", [])
        if v["name"] == "inbox" or v.get("persistentVolumeClaim", {}).get("claimName") == expected
    ]
    app = [c for c in spec.get("containers", []) if c["name"] == "projects"]
    require(len(app) == 1 and len(volumes) == 1, "Missing Projects inbox")
    source = volumes[0].get("persistentVolumeClaim", {})
    mounts = [m for m in app[0].get("volumeMounts", [])
              if m["name"] == "inbox" or m["mountPath"] == "/studio/inbox"]
    require(
        volumes[0]["name"] == "inbox"
        and source.get("claimName") == expected and source.get("readOnly") is True
        and expected != "restoration-production"
        and len(mounts) == 1 and mounts[0]["name"] == "inbox"
        and mounts[0]["mountPath"] == "/studio/inbox"
        and mounts[0].get("readOnly") is True
        and not mounts[0].get("subPath") and not mounts[0].get("subPathExpr")
        and not app[0].get("command")
        and app[0].get("args") == ["--inbox", "/studio/inbox"],
        "Expected the original read-only inbox and Projects arguments.",
    )


def render(text, image, source, base, identity, catalog=None, *, projects=False, inbox_claim=None):
    require(re.fullmatch(IMAGE, image), "Use a Studio local image tagged latest")
    require(re.fullmatch("[0-9a-f]{40}", source), "Select the full approved commit")
    require(
        re.fullmatch(r"python:latest@" + SHA, base),
        "Record the resolved Python base when building",
    )
    require(re.fullmatch(SHA, identity), "Missing built image ID")
    if projects:
        require(catalog is None, "Project storage is independent of the review catalog")
        marker = "restoration-studio.local/role: projects"
        stamp = marker
        expected = "restoration-studio-projects:latest"
    else:
        require(
            isinstance(catalog, str) and re.fullmatch("[0-9a-f]{64}", catalog),
            "Missing catalog digest",
        )
        marker = 'restoration-studio.local/catalog: ""'
        stamp = f'restoration-studio.local/catalog: "{catalog}"'
        expected = "restoration-studio:latest"
    for marker, replacement in [
        ("image: " + expected, "image: " + image),
        ("restoration-studio.local/build: local", f'restoration-studio.local/build: "{source}"'),
        (
            marker,
            (
                f"{stamp}\n"
                f'        restoration-studio.local/image: "{identity}"\n'
                f'        restoration-studio.local/base: "{base}"'
            ),
        ),
    ]:
        require(
            text.count(marker) == 1,
            "Unexpected deployment template. Review before rendering.",
        )
        text = text.replace(marker, replacement)
    if inbox_claim is not None:
        require(projects, "Only Projects can mount an inbox claim")
        text = with_inbox(text, inbox_claim)
    metadata = {
        "image": image,
        "build": source,
        "base": base,
        "imageID": identity,
        "revision": catalog,
        "manifestSha256": sha(text.encode()),
    }
    if projects:
        metadata.pop("revision")
        metadata.update(role="projects", protocol=1)
        if inbox_claim is not None:
            metadata["inboxClaim"] = inbox_claim
    return metadata, text


def docker(*cmd):
    return json.loads(subprocess.check_output(["docker", *cmd], timeout=30))


def package(args):
    require(re.fullmatch(IMAGE, args.image), "Select a Studio image")
    projects = args.role == "projects"
    require(
        (args.catalog is None) == projects,
        "The review profile alone requires a catalog",
    )
    filename = "projects.yaml" if projects else "studio.yaml"
    template = (APP / "k8s" / filename).read_text(encoding="utf8")
    identity, source, base, role = docker(
        "image",
        "inspect",
        "--format",
        '[{{json .Id}},{{json (index .Config.Labels "org.opencontainers.image.revision")}},'
        '{{json (index .Config.Labels "org.opencontainers.image.base.name")}},'
        '{{json (index .Config.Labels "restoration-studio.local/role")}}]',
        args.image,
    )
    require(source == args.commit, "Selected tag differs from the reviewed build")
    require(
        (role == "projects") == projects,
        "Image role differs from the requested profile",
    )
    record, manifest = render(
        template,
        args.image,
        source,
        base,
        identity,
        sha(args.catalog.read_bytes()) if args.catalog else None,
        projects=projects,
        inbox_claim=args.inbox_claim,
    )
    args.destination.mkdir(parents=True, exist_ok=False)
    (args.destination / filename).write_bytes(manifest.encode())
    (args.destination / "release.json").write_bytes(
        (json.dumps(record, indent=2) + "\n").encode()
    )
    print(json.dumps(record))


def compare(record, ready, actual):
    keys = (
        ("build", "role", "protocol")
        if record.get("role") == "projects"
        else ("build", "revision")
    )
    require(
        ready.get("ok") is True and all(ready.get(k) == record[k] for k in keys),
        "Readiness differs from the selected build, role or review library",
    )
    require(
        actual == record["imageID"],
        "Running image ID differs. Keep the release on hold and reconcile digests.",
    )


def verify_pod(record, pod, ready):
    items = pod.get("items", [])
    require(
        len(items) == 1,
        "Select exactly one Studio writer using a label-filtered Pod list",
    )
    item = items[0]
    require(not item["metadata"].get("deletionTimestamp"), "Studio is terminating")
    annotations = item["metadata"]["annotations"]
    projects = record.get("role") == "projects"
    for key, field in (
        ("build", "build"),
        ("role", "role") if projects else ("catalog", "revision"),
        ("image", "imageID"),
        ("base", "base"),
    ):
        require(
            annotations["restoration-studio.local/" + key] == record[field], "Stale Pod template"
        )
    if "inboxClaim" in record:
        verify_inbox(item.get("spec", {}), record["inboxClaim"])
    statuses = item["status"]["containerStatuses"]
    require(
        len(statuses) == 1
        and statuses[0]["name"] == ("projects" if projects else "studio")
        and statuses[0]["ready"],
        "Expected one ready Studio container",
    )
    running = statuses[0]["imageID"].split("@")[-1].split("://")[-1]
    compare(record, ready, running)


def verify(args):
    data = json.loads((args.release / "release.json").read_bytes())
    filename = "projects.yaml" if data.get("role") == "projects" else "studio.yaml"
    port = 8777 if filename == "projects.yaml" else 8776
    require(
        sha((args.release / filename).read_bytes()) == data["manifestSha256"],
        "Deployment file changed",
    )
    if args.container:
        require("inboxClaim" not in data, "Verify this Kubernetes receipt against a Pod")
        require(
            re.fullmatch("[0-9a-f]{64}", args.container),
            "Use a full local container ID",
        )
        actual, status = docker(
            "inspect",
            "--type",
            "container",
            "--format",
            "[{{json .Image}},{{json .State.Health.Status}}]",
            args.container,
        )
        require(status == "healthy", "Docker health is not green")
        ready = docker(
            "exec",
            args.container,
            "python",
            "-B",
            "-c",
            f"import urllib.request as u; print(u.urlopen('http://127.0.0.1:{port}/readyz',timeout=4).read().decode())",
        )
        compare(data, ready, actual)
    else:
        require(args.ready, "Supply the readiness JSON from the selected forwarded Pod")
        verify_pod(
            data,
            json.loads(args.pods.read_bytes()),
            json.loads(args.ready.read_bytes()),
        )
    print("Running image, readiness and build match the selected release.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(required=True)
    make = sub.add_parser(
        "render",
        help="Read immutable evidence from the local image and render a deployment",
    )
    make.add_argument("--commit", required=True)
    make.add_argument("--role", choices=("studio", "projects"), default="studio")
    make.add_argument("--catalog", type=Path)
    make.add_argument("--image")
    make.add_argument("--inbox-claim", help="Existing read-only media PVC for Projects")
    make.add_argument("destination", type=Path)
    make.set_defaults(run=package)
    check = sub.add_parser(
        "check", help="Compare a running instance against the retained release receipt"
    )
    check.add_argument("release", type=Path)
    one = check.add_mutually_exclusive_group(required=True)
    one.add_argument("--container")
    one.add_argument("--pods", type=Path)
    check.add_argument("--ready", type=Path)
    check.set_defaults(run=verify)
    args = cli.parse_args()
    if args.run is package and not args.image:
        args.image = (
            "restoration-studio-projects:latest"
            if args.role == "projects"
            else "restoration-studio:latest"
        )
    args.run(args)


if __name__ == "__main__":
    main()
