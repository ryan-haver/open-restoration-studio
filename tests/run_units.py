"""Run unit discovery and emit counts without copying local paths or logs."""

import json
import os
import sys
import unittest
from pathlib import Path

if __name__ == "__main__":
    if not __debug__:
        sys.exit("Enable Python assertions.")
    suite = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(verbosity=0).run(suite)
    summary = {
        "ran": result.testsRun,
        "skipped": len(result.skipped),
        "expectedFailures": len(result.expectedFailures),
    }
    with (Path(os.environ["STUDIO_QA_OUT"]) / "units.json").open(
        "x", encoding="utf8"
    ) as output:
        json.dump(summary, output)
    if not result.wasSuccessful() or not result.testsRun:
        sys.exit(1)
