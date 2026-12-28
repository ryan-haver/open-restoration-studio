"""Offline contracts for Projects. No host, model registration or cluster required."""

import sys
import unittest
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desk.features import inspect, MANDATORY
from desk.core import Problem
from desk.backup import clean
from projects import select_inbox
from tools.release import APP, render, compare, verify_pod


class TestDeployment(unittest.TestCase):
    def test_roles(self):
        template = (APP / "k8s/projects.yaml").read_text(encoding="utf8")
        image = "restoration-studio-projects:latest"
        base = "python:latest@sha256:" + "2" * 64
        identity = "sha256:" + "3" * 64
        build = "4" * 40
        record, manifest = render(template, image, build, base, identity, projects=True)
        self.assertIn(identity, manifest)
        self.assertNotIn("catalog", manifest)
        next_version = render(template, image, "5" * 40, base, identity, projects=True)
        self.assertNotEqual(next_version[0]["manifestSha256"], record["manifestSha256"])
        self.assertEqual(
            (record, manifest),
            render(template, image, build, base, identity, projects=True),
        )
        ready = dict(ok=True, role="projects", build=build, protocol=1)
        compare(record, ready, identity)
        tag = "restoration-studio.local/"
        pod = {
            "metadata": {
                "annotations": {
                    tag + "role": "projects",
                    tag + "image": identity,
                    tag + "build": build,
                    tag + "base": base,
                }
            },
            "status": {
                "containerStatuses": [
                    dict(name="projects", ready=True, imageID="docker://" + identity)
                ]
            },
        }
        verify_pod(record, dict(items=[pod]), ready)
        for bad in (
            ready | dict(role="studio"),
            ready | dict(protocol=2),
            dict(ok=True, build=build, revision="a" * 64),
        ):
            with self.assertRaises(ValueError):
                compare(record, bad, identity)
        with self.assertRaises(ValueError):
            compare(next_version[0], ready, identity)
        with self.assertRaises(ValueError):
            render(template, image, build, base, identity, "3" * 64, projects=True)
        with self.assertRaises(ValueError):
            render(
                (APP / "k8s/studio.yaml").read_text(encoding="utf8"),
                image,
                build,
                base,
                identity,
                projects=True,
            )
        with self.assertRaises(ValueError):
            verify_pod(record, dict(items=[pod, pod]), ready)
        pod["status"]["containerStatuses"][0]["ready"] = False
        with self.assertRaises(ValueError):
            verify_pod(record, dict(items=[pod]), ready)

    def test_read_only_inbox(self):
        from tools.release import verify_inbox
        template = (APP / "k8s/projects.yaml").read_text(encoding="utf8")
        args = (template, "restoration-studio-projects:latest", "a" * 40,
                "python:latest@sha256:" + "b" * 64, "sha256:" + "c" * 64)
        for value in ("", "UPPER", "a..b", "../media", "x\n", "restoration-production", "a"*64):
            with self.assertRaises(ValueError):
                render(*args, projects=True, inbox_claim=value)
        record, text = render(*args, projects=True, inbox_claim="originals")
        self.assertEqual(record["inboxClaim"], "originals")
        self.assertIn('claimName: "originals"', text)
        self.assertNotEqual(record["manifestSha256"], render(*args, projects=True)[0]["manifestSha256"])
        mount = dict(name="inbox", mountPath="/studio/inbox", readOnly=True)
        claim = dict(claimName="originals", readOnly=True)
        pod = dict(volumes=[dict(name="inbox", persistentVolumeClaim=claim)],
                   containers=[dict(name="projects", volumeMounts=[mount], args=["--inbox", "/studio/inbox"])])
        verify_inbox(pod, "originals")
        for target in (mount, claim):
            target["readOnly"] = False
            with self.assertRaises(ValueError):
                verify_inbox(pod, "originals")
            target["readOnly"] = True
        with self.assertRaises(ValueError):
            verify_inbox(pod, "different")
        pod["volumes"].append(dict(name="second", persistentVolumeClaim=dict(claimName="originals")))
        with self.assertRaises(ValueError):
            verify_inbox(pod, "originals")

    def test_workstation(self):
        def fake(tool, flag):
            if flag == "-version":
                return f"{tool} version example"
            if flag == "-demuxers":
                return "  D matroska,webm\n D dvdvideo"
            return "\n".join(
                ("" if flag == "-bsfs" else "TS ") + v for v in MANDATORY[flag]
            )

        self.assertTrue(inspect(fake)["dvd"])
        data = inspect(
            lambda t, f: (
                fake(t, f).replace("dvdvideo", "") if t == "ffprobe" else fake(t, f)
            )
        )
        self.assertFalse(data["dvd"])
        self.assertTrue(data["manual"])
        self.assertIn("alac", data["unavailableFormats"]["screening"])
        self.assertNotIn("preservation", data["unavailableFormats"])
        for key in (
            "setts",
            "libx264",
            "scale",
            "ffv1",
            "bwdif",
            "fieldmatch",
            "ebur128",
            "hqdn3d",
            "blend",
            "maskedmerge",
            "unsharp",
            "aformat",
            "asetpts",
            "trim",
            "select",
            "split",
            "setfield",
            "hstack",
            "metadata",
            "fps",
            "framehash",
            "hash",
            "srt",
            "ass",
            "png",
            "image2pipe",
        ):
            with self.subTest(missing=key), self.assertRaisesRegex(Problem, key):
                inspect(
                    lambda t, f, missing=key: "\n".join(
                        line
                        for line in fake(t, f).splitlines()
                        if missing not in line.split()
                    )
                )

    def test_inbox_location(self):
        with tempfile.TemporaryDirectory() as here:
            base = Path(here).resolve()
            root = base / "production"
            stock = base / "episodes"
            stock.mkdir()
            self.assertEqual(select_inbox(root, None), root / "inbox")
            self.assertEqual(select_inbox(root, stock), stock)
            for bad in (
                APP,
                APP.parent,
                APP / "desk",
                APP / "desk" / "web",
                base,
                root,
                base / "missing",
            ):
                with (
                    self.subTest(bad=bad),
                    self.assertRaisesRegex(Problem, "outside the application"),
                ):
                    select_inbox(root, bad)
            self.assertFalse(root.exists())

    def test_portable(self):
        self.assertEqual(clean("inbox/山谷 01.mkv"), ("inbox", "山谷 01.mkv"))
        for name in [
            "a.mkv ",
            "NUL.srt",
            "com1.avi",
            "con",
            "prn.json",
            "bad*file.mkv",
            "audio?.wav",
        ]:
            with self.assertRaises(Problem):
                clean("inbox/" + name)
