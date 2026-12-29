"""Run replacement cut review against a disposable metadata-only fixture."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from desk_cases import server
from test_reconform import cue, prepare, Store


def check(folder, view, channel):
    (folder / "workspace").mkdir()
    st = Store(folder / "workspace")
    try:
        project = st.project(dict(name="Season", language="English", mode="manual"))[
            "id"
        ]
        old = prepare(st, project, "Old")
        st.change(
            old["id"],
            old["rev"],
            "cues",
            dict(cues=[cue(40, 240, "First"), cue(410, 470, "Last")]),
        )
        new = prepare(st, project, "Revised")
        st.view(new["id"])
    finally:
        st.close()
    with server(folder) as origin:
        url = origin + "/#episode/" + new["id"] + "/english"
        process = subprocess.run(
            ["node", Path(__file__).with_name("map-browser.cjs"), url, view, channel],
            check=True,
            timeout=90, text=True, stdout=subprocess.PIPE,
        )
        row = json.loads(process.stdout)
        if row != [view, "assisted", "manual fallback without providers", "passed"]:
            raise RuntimeError("Missing assisted fallback receipt.")
        return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser", choices=["chrome", "msedge", "chromium"], default="chrome"
    )
    args = parser.parse_args()
    results = []
    for mode in ("Easy", "Advanced"):
        with tempfile.TemporaryDirectory() as temp:
            results.append(check(Path(temp), mode, args.browser))
    print(json.dumps(results))
