"""Offline regressions for the image evidence, dependency locks and operational events."""

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desk import operations, providers
from desk.core import Problem
from tools.image_evidence import inspect

APP = Path(__file__).resolve().parents[1]


class Evidence(unittest.TestCase):
    def test_runtime_dependencies_match_hash_locks(self):
        for stem in ("requirements", "requirements-projects", "requirements-checks"):
            expected = [
                r.removesuffix(".txt") + ".lock" if r.startswith("-r ") else r
                for r in (APP / (stem + ".txt")).read_text().splitlines()
                if r and not r.startswith(("#", "pywin32=="))
            ]
            locked = []
            entries = (
                (APP / (stem + ".lock")).read_text().replace("\\\n", "").splitlines()
            )
            for line in entries:
                if not line or line.startswith("#"):
                    continue
                if line.startswith("-r "):
                    locked.append(line)
                    continue
                package, *hashes = line.split()
                self.assertTrue(hashes)
                for value in hashes:
                    self.assertRegex(value, r"^--hash=sha256:[a-f0-9]{64}$")
                locked.append(package)
            self.assertEqual(expected, locked)
        bases = {
            (APP / p).read_text().split("ARG PYTHON_IMAGE=")[1].splitlines()[0]
            for p in ("Dockerfile", "Dockerfile.projects")
        }
        self.assertEqual(len(bases), 1)
        (base,) = bases
        self.assertRegex(base, r"^python:3\.12-slim@sha256:[a-f0-9]{64}$")
        for path in ("compose.yaml", "compose.projects.yaml"):
            self.assertIn(base, (APP / path).read_text())

    def test_image_identity_subject_and_blobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            blobs = root / "blobs" / "sha256"
            blobs.mkdir(parents=True)

            def add(obj):
                data = json.dumps(obj).encode()
                name = hashlib.sha256(data).hexdigest()
                (blobs / name).write_bytes(data)
                return {"size": len(data), "digest": "sha256:" + name}

            commit = "f" * 40
            base = "python:3.12-slim@sha256:" + "c" * 64
            config = add(
                {
                    "config": {
                        "User": "10001:10001",
                        "Labels": {
                            "org.opencontainers.image.revision": commit,
                            "org.opencontainers.image.base.name": base,
                        },
                    }
                }
            )
            layer = add("synthetic")
            manifest = add({"config": config, "layers": [layer]})
            manifest["platform"] = {"os": "linux", "architecture": "amd64"}

            def assemble(subject):
                att = add(
                    {
                        "layers": [
                            add(
                                {
                                    "predicateType": kind,
                                    "predicate": predicate,
                                    "subject": [{"digest": {"sha256": subject}}],
                                }
                            )
                            for kind, predicate in [
                                (
                                    "https://spdx.dev/Document",
                                    {"packages": [{"name": "aiohttp"}]},
                                ),
                                (
                                    "https://slsa.dev/provenance/v1",
                                    {"buildDefinition": {}},
                                ),
                            ]
                        ]
                    }
                )
                att["annotations"] = {"vnd.docker.reference.digest": manifest["digest"]}
                (root / "index.json").write_text(
                    json.dumps({"manifests": [manifest, att]})
                )

            args = (root, "studio", commit, base)
            assemble("a" * 64)
            self.assertRaisesRegex(ValueError, "another image", inspect, *args)
            assemble(manifest["digest"][7:])
            info, evidence = inspect(*args)
            self.assertEqual(info["digest"], manifest["digest"])
            self.assertEqual(set(evidence), {"spdx", "provenance"})
            self.assertRaisesRegex(
                ValueError, "identity", inspect, root, "studio", "b" * 40, base
            )
            (blobs / layer["digest"][7:]).write_bytes(b"changed")
            self.assertRaisesRegex(ValueError, "blob differs", inspect, *args)

    def test_missing_model_stops_before_runtime_and_telemetry_is_optional(self):
        with patch.object(providers, "available", return_value=False):
            self.assertRaises(
                Problem, providers.verify, {"identity": "fixture"}, "fixture"
            )
        with patch("desk.operations.subprocess.check_output", side_effect=OSError):
            self.assertEqual(operations.gpu_used(), -1)
        output = io.StringIO()
        with (
            contextlib.redirect_stderr(output),
            patch.dict(os.environ, STUDIO_EVENTS="0"),
        ):
            operations.event("started", trace="test")
            self.assertEqual(output.getvalue(), "")
            os.environ["STUDIO_EVENTS"] = "1"
            operations.event("finished", trace="test", state="failed")
        self.assertEqual(
            set(json.loads(output.getvalue())), {"event", "trace", "state", "time"}
        )
