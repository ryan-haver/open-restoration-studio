"""Exercise the two locally loaded candidates in fresh, uniquely named Compose projects."""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

from test_studio import fixture

APP = Path(__file__).resolve().parents[1]


def run(*cmd, env=None, timeout=180):
    return subprocess.check_output(cmd, cwd=APP, env=env, timeout=timeout)


def check(role, sha, image, expected, root):
    review = role == "studio"
    filename = "compose.yaml" if review else "compose.projects.yaml"
    prefix = "qualification-" + uuid.uuid4().hex
    environment = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COMPOSE_", "STUDIO_", "PROJECTS_"))
    }
    environment.update(
        STUDIO_BUILD=sha,
        STUDIO_LIBRARY=str(root / "library"),
        STUDIO_PORT="0",
        PROJECTS_PORT="0",
        COMPOSE_DISABLE_ENV_FILE="1",
    )
    overlay = root / "override.json"
    overlay.write_text(json.dumps({"services": {role: {"image": image}}}))
    base = [
        "docker",
        "compose",
        "-p",
        prefix,
        "-f",
        filename,
        "-f",
        str(overlay),
        "--profile",
        "production",
    ]

    def compose(*args):
        return run(*base, *args, env=environment)

    def up():
        compose(
            "up",
            "-d",
            "--no-build",
            "--force-recreate",
            "--wait",
            "--wait-timeout",
            "120",
        )
        container = compose("ps", "-q", role).decode().strip()
        (info,) = json.loads(run("docker", "inspect", container))
        assert info["Image"] == expected and info["HostConfig"]["ReadonlyRootfs"]
        assert info["Config"]["User"] == "10001:10001"
        return container

    def client(*args):
        return compose(
            "exec",
            "-T",
            "-e",
            "PYTHONPATH=/studio/app",
            role,
            "python",
            "-B",
            "/tmp/client.py",
            *args,
        )

    def copy(container):
        run("docker", "cp", "tests/container_client.py", container + ":/tmp/client.py")

    def request(path, note=None):
        host = compose("port", role, "8776").decode().strip()
        assert host.startswith("127.0.0.1:")
        origin = "http://" + host
        with urlopen(
            Request(
                origin + path,
                data=json.dumps(note).encode() if note else None,
                headers={
                    "Origin": origin,
                    "Content-Type": "application/json",
                    "X-Review-Revision": revision,
                },
            ),
            timeout=15,
        ) as resp:
            return json.load(resp)

    try:
        first = up()
        if review:
            revision = ""
            ready = request("/readyz")
            assert ready["build"] == sha and ready["ok"]
            revision = ready["revision"]
            request(
                "/api/notes",
                [
                    {
                        "key": "E001",
                        "kind": "picture",
                        "frame": 102,
                        "text": "Generated",
                        "author": "Fixture",
                    }
                ],
            )
            assert up() != first and request("/readyz") == ready
            notes = request("/api/notes")
            assert len(notes) == 1 and notes[0]["text"] == "Generated"
            return {"recreated": True, "verifiedNotes": 1}
        copy(first)
        evidence = json.loads(client("produce"))
        bundle = root / "proof.zip"
        run("docker", "cp", first + ":/tmp/proof.zip", str(bundle))
        bundle.chmod(0o644)
        second = up()
        assert second != first
        copy(second)
        client("reopen", evidence["key"], evidence["master"])
        # An independent container sees only the transfer bundle and the test driver.
        restored = run(
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--tmpfs",
            "/tmp:mode=1777",
            "--tmpfs",
            "/studio/production:uid=10001,gid=10001,mode=0700",
            "-v",
            str(bundle) + ":/proof.zip:ro",
            "-v",
            str(APP / "tests/container_client.py") + ":/client.py:ro",
            "-e",
            "PYTHONPATH=/studio/app",
            "--entrypoint",
            "python",
            expected,
            "-B",
            "/client.py",
            "restore",
            evidence["key"],
            evidence["digest"],
            evidence["master"],
        )
        assert json.loads(restored) == {"episodes": 1, "approved": 1}
        return {
            k: evidence[k]
            for k in ("ffmpeg", "dvd", "frames", "audioSamples", "master")
        } | {"recreated": True, "coldRestore": True}
    except Exception:
        sys.stderr.buffer.write(compose("logs", "--tail", "50"))
        raise
    finally:
        compose("down", "--volumes", "--timeout", "125")


if __name__ == "__main__":
    if (
        not __debug__
        or os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        sys.exit("Use a disposable GitHub-hosted runner with assertions enabled.")
    dest = Path(sys.argv[1])
    report = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        fixture(root / "library")
        for role in ("studio", "projects"):
            info = json.loads((dest / (role + ".json")).read_bytes())
            report[role] = check(
                role, os.environ["GITHUB_SHA"], info["tag"], info["config"], root
            )
    (dest / "containers.json").write_text(json.dumps(report, indent=2))
    print(report)
