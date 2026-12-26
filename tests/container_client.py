"""Run inside a disposable CI container via tests/containers.py."""

from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import urlopen, Request
from desk.core import fingerprint


def get(route):
    with urlopen(origin + route, timeout=10) as reply:
        return json.load(reply)


def post(route, payload):
    headers = {
        "X-Desk-Key": token,
        "Content-Type": "application/json",
        "Origin": origin,
    }
    try:
        with urlopen(
            Request(origin + route, data=json.dumps(payload).encode(), headers=headers),
            timeout=30,
        ) as reply:
            return json.load(reply)
    except HTTPError as exc:
        raise AssertionError((route, exc.code, exc.read()[:280])) from exc


def check_approved(ep, expected):
    assert ep["signatures"]["release"]["file"] == expected
    with urlopen(
        origin + "/v1/files/" + ep["versions"]["master"] + "/master.mkv", timeout=10
    ) as reply:
        assert "approved-" in reply.headers["Content-Disposition"]
        assert hashlib.sha256(reply.read()).hexdigest() == expected


def produce(root):
    assert not desk["episodes"] and not desk["projects"] and not desk["providers"]
    f = root / "inbox" / "test.mkv"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:r=25:d=3",
            "-f",
            "lavfi",
            "-i",
            "sine=f=440:r=48000:d=3",
            "-c:v",
            "ffv1",
            "-c:a",
            "pcm_s16le",
            str(f),
        ],
        check=True,
    )
    p = post(
        "/v1/projects",
        dict(name="Smoke", mode="manual", language="English", goal="english"),
    )
    items = get("/v1/inbox")
    batch = post(
        "/v1/projects/" + p["id"] + "/import", dict(ids=[items[0]["id"]], analyze=False)
    )
    assert not batch["issues"]
    key = "/v1/episodes/" + batch["added"][0]["episode"]

    def change(action, **values):
        return post(key + "/action", dict(action=action, rev=get(key)["rev"], **values))

    def execute(stage):
        job = change("queue", kind=stage)["job"]
        for _ in range(330):
            ep = get(key)
            row = next(j for j in ep["jobs"] if j["id"] == job)
            if row["state"] == "done":
                assert ep["versions"][stage] == job
                return job
            if row["state"] not in ("queued", "running"):
                place = root / "attempts" / job
                tail = (place / "worker.log").read_text(errors="replace")[-740:]
                for movie in [
                    place / "snapshot" / "review.mp4",
                    place / "output" / "picture.mkv",
                ]:
                    if movie.is_file():
                        trace = json.loads(
                            subprocess.check_output(
                                [
                                    "ffprobe",
                                    "-v",
                                    "error",
                                    "-select_streams",
                                    "v:0",
                                    "-show_frames",
                                    "-show_entries",
                                    "stream=avg_frame_rate,r_frame_rate,time_base:frame=pts_time,duration_time",
                                    "-of",
                                    "json",
                                    str(movie),
                                ]
                            )
                        )
                        tail += (
                            movie.name
                            + str(trace["streams"])
                            + str([x.get("pts_time") for x in trace["frames"][:8]])
                            + str(trace["frames"][-1].get("duration_time"))
                        )
                raise AssertionError((stage, row["detail"], tail))
            time.sleep(0.08)
        raise TimeoutError(stage)

    execute("probe")
    change("confirm", confirmed=True, fields="progressive")
    execute("conform")
    change("recipe", treatment="scale", size=480)
    review = dict(name="Fixture", note="Generated signal only.", checked=True)
    for stage, kind in (("sample", "sample"), ("picture", "render")):
        job = execute(kind)
        fixture = get(key)
        warnings = fixture["results"][kind]["warnings"]
        for row in fixture["inspection"]["rows"]:
            seen = sorted({warnings[i]["frame"] for i in row["flags"]})
            change(
                "reviewShot",
                job=job,
                shot=row["shot"],
                seen=seen,
                frame=seen[0] if seen else row["first"],
                verdict="checked",
                **review,
            )
        change("signPicture", stage=stage, job=job, **review)
    change("cues", cues=[{"in": 320, "out": 2080, "en": "Across the bridge."}])
    change("signLanguage", job=execute("language"), **review)
    execute("master")
    ep = get(key)
    r = ep["results"]["master"]
    assert r["passed"] and r["subtitles"] == 1
    assert r["clock"]["frames"] == 75 and r["clock"]["audioSamples"] == 144000
    assert r["size"] == [640, 480] and r["clock"]["audioDifferenceMs"] == 0
    change(
        "approve",
        name="Fixture",
        checked=True,
        rights=True,
        compared=True,
        playback="Technical verification only.",
        verification=r["files"]["verification.json"]["sha"],
        digest=ep["digest"],
    )
    check_approved(get(key), r["masterSha256"])
    post("/v1/queue", dict(action="pause"))
    item = post("/v1/backups", dict(confirmed=True))
    for _ in range(160):
        status = get("/v1/backups")
        if not status["busy"]:
            break
        time.sleep(0.1)
    assert status["recent"], status["current"]
    snap = status["recent"][0]
    assert snap["id"] == item["id"]
    with urlopen(origin + "/v1/backups/" + item["id"], timeout=30) as reply:
        bundle = reply.read()
    assert hashlib.sha256(bundle).hexdigest() == snap["sha256"]
    Path("/tmp/proof.zip").write_bytes(bundle)
    tag = (
        subprocess.check_output(["ffmpeg", "-version"])
        .decode()
        .splitlines()[0]
        .split()[2]
    )
    dvd = all(
        b"dvdvideo" in subprocess.check_output([tool, "-hide_banner", "-demuxers"])
        for tool in ["ffmpeg", "ffprobe"]
    )
    print(
        json.dumps(
            dict(
                key=key,
                backup=snap["id"],
                digest=snap["sha256"],
                master=r["masterSha256"],
                frames=75,
                audioSamples=144000,
                ffmpeg=tag,
                dvd=dvd,
                python=sys.version.split()[0],
                size=r["size"],
            )
        )
    )


def restore():
    key, sha, master = sys.argv[2:]
    target = Path("/studio/production/recovered")
    p = subprocess.run(
        [
            sys.executable,
            "-B",
            "tools/workspace_snapshot.py",
            "restore",
            "--target",
            str(target),
            "--bundle",
            "/proof.zip",
            "--sha256",
            sha,
        ],
        check=True,
        stdout=subprocess.PIPE,
    )
    counts = json.loads(p.stdout)
    assert counts == {"episodes": 1, "approved": 1}
    with subprocess.Popen(
        [
            sys.executable,
            "-B",
            "projects.py",
            "--port",
            "8778",
            "--max-runtime",
            "45",
            "--production-root",
            str(target),
        ],
        stdout=subprocess.DEVNULL,
    ) as proc:
        try:
            for _ in range(70):
                if proc.poll() is not None:
                    raise RuntimeError("Recovered process failed")
                try:
                    info = get("/readyz")
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Recovery")
            assert (
                info["workspace"] == fingerprint(str(target))
                and get("/v1/desk")["paused"]
            )
            check_approved(get(key), master)
            print(json.dumps(counts))
        finally:
            proc.terminate()
            assert proc.wait(timeout=10) == 0


assert os.getuid() == 10001 and os.getgid() == 10001
origin = "http://127.0.0.1:8777"
if sys.argv[1] == "produce":
    ready = get("/readyz")
    assert ready["role"] == "projects" and ready["protocol"] == 1
    desk = get("/v1/desk")
    token = desk["guard"]
    root = Path("/studio/production/live")
    if not root.is_dir():
        root = root.parent
    assert (
        ready["workspace"] == fingerprint(str(root))
        and ready["build"] == os.environ["STUDIO_EXPECT_BUILD"]
    )
    produce(root)
elif sys.argv[1] == "reopen":
    check_approved(get(sys.argv[2]), sys.argv[3])
elif sys.argv[1] == "restore":
    origin = "http://127.0.0.1:8778"
    restore()
else:
    raise ValueError("Unknown check")
