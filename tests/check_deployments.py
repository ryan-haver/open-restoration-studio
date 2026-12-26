"""Validate resolved installation profiles and Kubernetes schemas offline. Starts no services."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import yaml
from kubernetes_validate import validate

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))


def output(args, env=None, stdin=None):
    return subprocess.run(
        args, stdout=subprocess.PIPE, check=True, timeout=45, env=env, input=stdin
    ).stdout


def check(condition, why):
    if not condition:
        raise ValueError(why)


def compose(files, name, env, guard):
    base = ["docker", "compose", "--project-directory", str(APP)]
    if name == "projects":
        base += ["--profile", "production"]
    for file in files:
        base += ["-f", str(APP / file)]
    base.append("config")
    output([*base, "--quiet"], env)
    services = output([*base, "--services"], env).decode().splitlines()
    check(services == [name], "Unexpected service set")
    data = output([*base, "--format", "json"], env)
    if guard:
        output(
            [
                sys.executable,
                "-B",
                str(guard),
                "--file",
                "-",
                "--format",
                "json",
                "--expected-service",
                name,
            ],
            env,
            data,
        )
    plan = json.loads(data)
    role = plan["services"][name]
    check(
        role["image"].endswith(":latest") and role["pull_policy"] == "never",
        "Local image required",
    )
    check(
        role["read_only"]
        and role["user"] == "10001:10001"
        and role["cap_drop"] == ["ALL"],
        "Review container limits",
    )
    check(
        "no-new-privileges:true" in role["security_opt"], "Check process restrictions"
    )
    ports = role["ports"]
    check(
        len(ports) == 1 and ports[0]["host_ip"] == "127.0.0.1",
        "Use a single private port",
    )
    mounts = {v["target"]: v for v in role["volumes"]}
    if name == "projects":
        check(
            plan["networks"]["private"]["internal"]
            and role["ports"][0]["target"] == 8777,
            "Private production network",
        )
        check(
            mounts["/studio/production"]["type"] == "volume"
            and len(mounts) == len(files),
            "One writable production volume",
        )
        if len(files) > 1:
            check(
                mounts["/studio/inbox"]["read_only"]
                and not mounts["/studio/inbox"].get("bind", {}).get("create_host_path"),
                "Inbox must exist and be read-only",
            )
    else:
        check(
            mounts["/studio/library"]["read_only"]
            and mounts["/studio/work"]["type"] == "volume",
            "Separate immutable library",
        )
    return {
        "inputs": files,
        "roles": services,
        "port": ports[0]["target"],
        "mounts": sorted(mounts),
        "contractValidator": bool(guard),
    }


def cluster(file, version, *, inbox=False):
    data = file.read_bytes()
    if inbox:
        from tools.release import with_inbox
        data = with_inbox(data.decode("utf8"), "studio-source").encode()
    docs = list(yaml.safe_load_all(data))
    for doc in docs:
        validate(doc, desired_version=version, strict=True)
    resources = {d["kind"]: d for d in docs}
    check(
        len(docs) == 4 and len(resources) == 4, "Expected exactly one set of resources"
    )
    selector = resources["Service"]["spec"]["selector"]
    policy = resources["NetworkPolicy"]["spec"]
    check(
        policy["podSelector"]["matchLabels"] == selector
        and not policy["ingress"]
        and not policy["egress"],
        "Check default deny policy",
    )
    check(
        set(policy["policyTypes"]) == {"Ingress", "Egress"},
        "Both policy directions required",
    )
    deploy = resources["Deployment"]["spec"]
    check(
        deploy["replicas"] == 1 and deploy["strategy"]["type"] == "Recreate",
        "Single writer",
    )
    check(
        selector
        == deploy["selector"]["matchLabels"]
        == deploy["template"]["metadata"]["labels"],
        "Selector mismatch",
    )
    pod = deploy["template"]["spec"]
    check(
        not pod["automountServiceAccountToken"]
        and pod["securityContext"]["runAsUser"] == 10001,
        "Check identity",
    )
    (role,) = pod["containers"]
    from tools.release import REGISTRY_IMAGE
    import re
    pinned = bool(re.fullmatch(REGISTRY_IMAGE, role["image"]))
    check(
        role["securityContext"]["readOnlyRootFilesystem"]
        and role["imagePullPolicy"] == ("IfNotPresent" if pinned else "Never"),
        "Use a pinned or preloaded image",
    )
    if role["name"] == "projects":
        mounted = [v for v in pod["volumes"] if v["name"] == "inbox"]
        if inbox or mounted or role.get("args"):
            from tools.release import verify_inbox
            check(len(mounted) == 1, "Expected an inbox volume")
            name = "studio-source" if inbox else mounted[0]["persistentVolumeClaim"]["claimName"]
            verify_inbox(pod, name)
        check(pod["terminationGracePeriodSeconds"] >= 120, "Allow worker shutdown")
        check(
            resources["PersistentVolumeClaim"]["spec"]["accessModes"]
            == ["ReadWriteOncePod"],
            "Production requires single-pod storage",
        )
    check(role["readinessProbe"]["httpGet"]["path"] == "/readyz", "Check readiness")
    return {
        "name": role["name"],
        "objects": list(resources),
        "sha256": hashlib.sha256(data).hexdigest(),
        "schema": version,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", default="1.34.0")
    p.add_argument("--validator", type=Path, help="Repository Compose validator")
    p.add_argument("--rendered", nargs="*", type=Path, default=[])
    args = p.parse_args()
    profiles = [
        (["compose.yaml"], "studio"),
        (["compose.projects.yaml"], "projects"),
        (["compose.projects.yaml", "compose.projects-inbox.yaml"], "projects"),
    ]
    env = os.environ | dict(
        STUDIO_LIBRARY=str(APP), STUDIO_OUTPUTS=str(APP), STUDIO_INBOX=str(APP)
    )
    from tools.release import render
    from tempfile import TemporaryDirectory
    pinned_checks = []
    with TemporaryDirectory() as tmp:
        for role in ("studio", "projects"):
            projects = role == "projects"
            template = (APP / "k8s" / (role + ".yaml")).read_text(encoding="utf8")
            _, manifest = render(
                template, "registry.example/studio/" + role + "@sha256:" + "a"*64,
                "b"*40, "python:3.12-slim@sha256:" + "c"*64, "sha256:" + "d"*64,
                None if projects else "e"*64, projects=projects,
                inbox_claim="studio-source" if projects else None,
                team_secret="studio-team", team_host="review.example",
            )
            dest = Path(tmp) / (role + ".yaml")
            dest.write_text(manifest, encoding="utf8")
            pinned_checks.append(cluster(dest, args.version))
    print(
        json.dumps(
            {
                "teamProfiles": pinned_checks,
                "compose": [
                    compose(files, role, env, args.validator)
                    for files, role in profiles
                ],
                "projectsInbox": cluster(APP / "k8s/projects.yaml", args.version, inbox=True),
                "kubernetes": [
                    cluster(f, args.version)
                    for f in [
                        APP / "k8s/studio.yaml",
                        APP / "k8s/projects.yaml",
                        *args.rendered,
                    ]
                ],
            },
            indent=2,
        )
    )
