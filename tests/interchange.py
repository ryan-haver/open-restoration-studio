"""Optional local interchange conformance check with independent readers.

Run from repository root with Python, Node, FFmpeg, OpenTimelineIO 0.18.1 and
otio-cmx3600-adapter 1.0.0. Uses generated data and pipes only.
"""

import json
from pathlib import Path
import subprocess
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def create(source, payload):
    return subprocess.check_output(
        ["node", "--input-type=module", "-e", source],
        input=json.dumps(payload).encode("utf8"),
        cwd=ROOT,
    )


def check():
    import opentimelineio as otio

    for rate, cut, end in [([25, 1], 50, 75), ([30000, 1001], 1800, 17982)]:
        data = {
            "results": {"conform": {"clock": {"frames": end, "fps": rate, "lead": 0}}},
            "draft": {"ranges": [{"first": 0, "end": cut}, {"first": cut, "end": end}]},
        }
        items = json.loads(
            create(
                """
          import {edl,timeline} from './desk/web/cutlist.js';
          import {readFileSync} from 'node:fs';
          const episode=JSON.parse(readFileSync(0,'utf8'));
          process.stdout.write(JSON.stringify([timeline(episode),edl(episode)]));
        """,
                data,
            )
        )
        for adapter, value in zip(["otio_json", "cmx_3600"], items, strict=True):
            options = {"rate": rate[0] / rate[1]} if adapter == "cmx_3600" else {}
            result = otio.adapters.read_from_string(
                value, adapter_name=adapter, **options
            )
            clips = [
                (x.source_range.start_time.value, x.duration().value)
                for x in result.tracks[0]
            ]
            if clips != [(0, cut), (cut, end - cut)] or result.duration().value != end:
                raise ValueError(
                    f"Incorrect frame count at {rate} in {adapter}: {clips}"
                )
            print(adapter, rate, clips)
    rows = [
        dict({"in": 400, "out": 1470}, en="Test A & B <test>\n漢字"),
        dict({"in": 1600, "out": 2400}, en="Second"),
    ]
    xml, vtt = json.loads(
        create(
            """
      import {captions} from './desk/web/timing.js';
      import {readFileSync} from 'node:fs';
      const rows=JSON.parse(readFileSync(0,'utf8'));
      process.stdout.write(JSON.stringify(['ttml','vtt'].map(fmt=>captions(rows,fmt,'en',false))));
    """,
            rows,
        )
    )
    ns = "{http://www.w3.org/ns/ttml}"
    cues = ET.fromstring(xml).findall(".//" + ns + "p")
    if (
        len(cues) != 2
        or cues[0].get("begin") != "00:00:00.400"
        or cues[0].get("end") != "00:00:01.470"
        or cues[0].text != "Test A & B <test>"
        or cues[0].find(ns + "br").tail != "漢字"
    ):
        raise ValueError("Incorrect TTML text or timing.")
    srt = (
        subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "webvtt",
                "-i",
                "pipe:0",
                "-map",
                "0:s:0",
                "-f",
                "srt",
                "-",
            ],
            input=vtt.encode(),
        )
        .decode()
        .replace("\r", "")
    )
    if "00:00:00,400 --> 00:00:01,470" not in srt or rows[0]["en"] not in srt:
        raise ValueError("Incorrect WebVTT text or timing.")
    print("TTML XML parse and WebVTT to SRT readback passed.")


if __name__ == "__main__":
    check()
