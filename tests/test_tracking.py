# Exercise browser motion proposals on synthetic source patches.

from pathlib import Path
import shutil
import subprocess
import unittest


class MotionTracking(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise the editor")
    def test_motion_proposals(self):
        subprocess.run(
            ["node", str(Path(__file__).with_name("tracking.mjs"))],
            check=True,
        )
