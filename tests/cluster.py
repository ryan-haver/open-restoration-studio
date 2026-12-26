"""Disposable single-node rehearsal. Never load a workstation kubeconfig."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import uuid
from hashlib import sha256
from pathlib import Path

import yaml
from test_studio import fixture

from tools.release import render

APP = Path(__file__).resolve().parents[1]

# The synthetic identity stays inside the test pod. No token in command arguments.
CLIENT = """
import json,sys
from urllib.error import HTTPError
from urllib.request import Request,urlopen
role,phase=sys.argv[1:]
key=json.load(open('/run/studio/team.json'))['gatewayKey']
desk=role=='projects'
root='http://127.0.0.1:'+('8777' if desk else '8776')
host='review.example'
headers={'Host':host,'Origin':'https://'+host,'Content-Type':'application/json',
         'X-Studio-User':'writer','X-Studio-Gateway':key}
def call(path,body=None,auth=True):
    r=Request(root+path,headers=headers if auth else {},
              data=json.dumps(body).encode() if body else None)
    with urlopen(r,timeout=12) as response:
        return json.load(response)
path='/v1/desk' if desk else '/api/catalog'
try:
    call(path,auth=False)
    raise AssertionError('Team required')
except HTTPError as error:
    assert error.code==403
state=call(path)
assert state['team']=={'id':'writer','role':'editor'}
if phase=='create':
    if desk:
        headers['X-Desk-Key']=state['guard']
        call('/v1/projects',dict(name='Fixture',language='English',mode='manual'))
    else:
        headers['X-Review-Revision']=call('/readyz')['revision']
        call('/api/notes',[dict(key='E001',kind='picture',frame=102,text='Check',author='local')])
if desk:
    items=call(path)['projects']
    assert len(items)==1 and items[0]['name']=='Fixture'
else:
    notes=call('/api/notes')
    assert len(notes)==1 and notes[0]['author']=='writer'
"""


def run(*args, data=None):
    return subprocess.check_output(args, input=data, timeout=200)


def exercise(base, dest):
    cluster = "studio-" + uuid.uuid4().hex[:10]
    kubeconfig = base / "test-kubeconfig"
    library = base / "library"
    fixture(library)
    revision = sha256((library / "catalog.json").read_bytes()).hexdigest()
    config = base / "kind.json"
    config.write_text(
        json.dumps(
            {
                "kind": "Cluster",
                "apiVersion": "kind.x-k8s.io/v1alpha4",
                "nodes": [
                    {
                        "role": "control-plane",
                        "extraMounts": [
                            {
                                "hostPath": str(library),
                                "containerPath": "/fixture",
                                "readOnly": True,
                            }
                        ],
                    }
                ],
            }
        )
    )

    def kube(*cmd, data=None):
        return run(
            "kubectl",
            "--kubeconfig",
            str(kubeconfig),
            "--context",
            "kind-" + cluster,
            *cmd,
            data=data,
        )

    def apply(resource):
        kube("apply", "-f", "-", data=json.dumps(resource).encode())

    # Never aim commands at an existing cluster.
    if cluster in run("kind", "get", "clusters").decode().split():
        raise RuntimeError("Choose a fresh test cluster")
    run(
        "kind",
        "create",
        "cluster",
        "--name",
        cluster,
        "--config",
        str(config),
        "--kubeconfig",
        str(kubeconfig),
        "--wait",
        "120s",
    )
    try:
        apply(
            {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {"name": "studio-team"},
                "stringData": {
                    "team.json": json.dumps(
                        {
                            "gatewayKey": secrets.token_urlsafe(48),
                            "members": {"writer": "editor"},
                        }
                    )
                },
            }
        )
        report = {}
        for role in ("studio", "projects"):
            projects = role == "projects"
            item = json.loads((dest / (role + ".json")).read_bytes())
            tag = item["tag"]
            run("kind", "load", "docker-image", tag, "--name", cluster)
            template = (APP / "k8s" / (role + ".yaml")).read_text()
            _, manifest = render(
                template,
                "restoration-studio-" + role + ":latest",
                item["commit"],
                item["base"],
                item["config"],
                None if projects else revision,
                projects=projects,
                team_secret="studio-team",
                team_host="review.example",
            )
            # kind's local-path provisioner lacks the production CSI single-pod mode.
            resources = list(yaml.safe_load_all(manifest))
            for obj in resources:
                if obj["kind"] == "PersistentVolumeClaim":
                    obj["spec"]["accessModes"] = ["ReadWriteOnce"]
                    obj["spec"]["resources"]["requests"]["storage"] = "1Gi"
                if obj["kind"] == "Deployment":
                    deployment = "deployment/" + obj["metadata"]["name"]
                    pod = obj["spec"]["template"]["spec"]
                    pod["containers"][0]["image"] = tag
                    if not projects:
                        v = next(v for v in pod["volumes"] if v["name"] == "library")
                        v.pop("persistentVolumeClaim")
                        v["hostPath"] = {"path": "/fixture", "type": "Directory"}
                apply(obj)
            for phase in ("create", "restart", "rollback"):
                if phase == "restart":
                    kube("rollout", "restart", deployment)
                if phase == "rollback":
                    kube("rollout", "undo", deployment, "--to-revision=1")
                kube("rollout", "status", deployment, "--timeout=140s")
                kube(
                    "exec", deployment, "--", "python", "-B", "-c", CLIENT, role, phase
                )
                print(role, phase, "OK", flush=True)
            report[role] = {
                "commit": item["commit"],
                "recreated": True,
                "templateRollback": True,
                "team": True,
                "storage": "kind RWO",
                "tag": tag,
            }
        (dest / "cluster.json").write_text(json.dumps(report, indent=2))
    except Exception:
        print(kube("get", "pods,pvc").decode())
        print(kube("get", "events", "--sort-by=.lastTimestamp").decode()[-1600:])
        raise
    finally:
        run(
            "kind",
            "delete",
            "cluster",
            "--name",
            cluster,
            "--kubeconfig",
            str(kubeconfig),
        )


if __name__ == "__main__":
    if (
        not __debug__
        or os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        sys.exit("Requires an isolated GitHub-hosted runner.")
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), Path(sys.argv[1]))
