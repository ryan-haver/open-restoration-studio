"""Offline release checks. No Docker, cluster or mounted data required."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.release import APP, compare, render, verify_pod


class TestRelease(unittest.TestCase):
    def test_team_image_and_identity_binding(self):
        import yaml

        pinned = "registry.example:5000/editor/studio@sha256:" + "a" * 64
        args = (
            self.template, pinned, "1" * 40, "python:3.12-slim@sha256:" + "b" * 64,
            "sha256:" + "c" * 64, "d" * 64,
        )
        record, body = render(*args,team_secret="review-team", team_host="studio.example")
        deploy = next(d for d in yaml.safe_load_all(body) if d["kind"] == "Deployment")
        pod = deploy["spec"]["template"]
        status = {"name":"studio", "ready":True, "imageID":pinned}
        pod["status"] = {"containerStatuses":[status]}
        running = {"items":[pod]}
        ready = {"ok":True, "build":record["build"], "revision":record["revision"]}
        verify_pod(record,running,ready)
        status["imageID"] = "sha256:" + "9"*64
        self.assertRaises(ValueError,verify_pod,record,running,ready)
        status["imageID"] = record["imageID"]
        verify_pod(record,running,ready)
        pod["spec"]["containers"][0]["image"] = "restoration-studio:latest"
        self.assertRaises(ValueError,verify_pod,record,running,ready)
        pod["spec"]["containers"][0]["image"] = pinned
        pod["spec"]["volumes"][0]["secret"]["secretName"]="other-team"
        self.assertRaises(ValueError,verify_pod,record,running,ready)
        self.assertRaises(ValueError,render,*args,team_secret="review-team")
        self.assertRaises(ValueError,render,*args,team_secret="x",team_host="not a host")
        self.assertRaises(ValueError,render,args[0],"registry.example/studio:latest",*args[2:])

    def setUp(self):
        self.template = (APP / "k8s/studio.yaml").read_text(encoding="utf8")

    def version(self, tag, identity):
        return render(
            self.template,
            "restoration-studio:latest",
            tag * 40,
            "python:latest@sha256:" + "c" * 64,
            "sha256:" + identity * 64,
            "d" * 64,
        )

    def test_release_change_and_rollback(self):
        previous = self.version("a", "1")
        current = self.version("b", "2")
        self.assertNotEqual(previous[0]["manifestSha256"], current[0]["manifestSha256"])
        self.assertEqual(self.version("a", "1"), previous)
        self.assertNotEqual(current, self.version("b", "3"))
        for record, body in (previous, current):
            self.assertIn(record["build"], body)
            self.assertIn(record["imageID"], body)
            self.assertIn(record["base"], body)
            self.assertIn("imagePullPolicy: Never", body)
            self.assertIn("replicas: 1", body)
            self.assertIn("type: Recreate", body)
        ready = {
            "ok": True,
            "build": current[0]["build"],
            "revision": current[0]["revision"],
        }
        compare(current[0], ready, current[0]["imageID"])
        with self.assertRaises(ValueError):
            compare(current[0], ready, previous[0]["imageID"])
        with self.assertRaises(ValueError):
            compare(previous[0], ready, previous[0]["imageID"])
        with self.assertRaises(ValueError):
            compare(current[0], dict(ready, revision="e" * 64), current[0]["imageID"])

    def test_runtime_and_template_must_agree(self):
        record, _ = self.version("a", "1")
        ready = {"ok": True, "build": record["build"], "revision": record["revision"]}
        annotations = {
            "restoration-studio.local/" + k: record[f]
            for k, f in (
                ("image", "imageID"),
                ("catalog", "revision"),
                ("build", "build"),
                ("base", "base"),
            )
        }
        container = {
            "name": "studio",
            "ready": True,
            "imageID": "docker://" + record["imageID"],
        }
        pod = {
            "metadata": {"annotations": annotations},
            "status": {"containerStatuses": [container]},
        }
        verify_pod(record, {"items": [pod]}, ready)
        with self.assertRaises(ValueError):
            verify_pod(record, {"items": [pod, pod]}, ready)
        container["imageID"] = "docker://sha256:" + "9" * 64
        with self.assertRaises(ValueError):
            verify_pod(record, {"items": [pod]}, ready)

    def test_no_unrecorded_build(self):
        with self.assertRaises(ValueError):
            self.version("x", "1")
        with self.assertRaises(ValueError):
            render(
                self.template,
                "restoration-studio:latest",
                "a" * 40,
                "python:latest",
                "sha256:" + "b" * 64,
                "f" * 64,
            )
