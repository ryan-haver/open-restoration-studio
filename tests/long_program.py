"""Exercise a 25-minute anamorphic PAL clock through the actual Review importer."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

APP = Path(__file__).resolve().parents[1]


def stamp(frame):
    minutes, ms = divmod(frame * 40, 60000)
    return f"00:{minutes:02}:{ms // 1000:02},{ms % 1000:03}"


def exercise(folder, seconds):
    frames = seconds * 25
    pulses = list(range(25, frames - 25, 250))
    chart = folder / "chart.mkv"
    captions = folder / "chart.srt"
    captions.write_text(
        "".join(
            f"{i}\n{stamp(f)} --> {stamp(f + 25)}\nMarker {i}\n\n"
            for i, f in enumerate(pulses, 1)
        )
    )
    signal = "eq(mod(n,250),25)"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-n",
            "-f",
            "lavfi",
            "-i",
            f"color=black:size=720x576:rate=25:duration={seconds}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=800:sample_rate=48000:duration={seconds}",
            "-vf",
            f"setsar=16/15,drawbox=color=white:t=fill:enable='{signal}'",
            "-af",
            f"asetnsamples=n=1920:p=0,volume='{signal}':eval=frame",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-preset",
            "ultrafast",
            "-bf",
            "0",
            "-g",
            "25",
            "-c:a",
            "flac",
            chart,
        ],
        check=True,
        timeout=600,
    )
    library = folder / "library"
    subprocess.run(
        [
            sys.executable,
            "-B",
            APP / "tools/import_cut.py",
            chart,
            library,
            "--key",
            "PAL",
            "--title",
            "PAL clock",
            "--project",
            "Synthetic",
            "--language",
            "Signals",
            "--english",
            captions,
        ],
        check=True,
        timeout=900,
    )
    subprocess.run(
        [sys.executable, "-B", APP / "studio.py", "--library", library, "--verify"],
        check=True,
        timeout=120,
    )
    cut = json.loads((library / "catalog.json").read_bytes())["catalog"]["items"][0]
    assert (
        cut["stop"] == frames and cut["duration"] == seconds * 1000 and cut["pts"] == 0
    )
    assert cut["aspect"] == [4, 3] and cut["fps"] == [25, 1]
    assert [(i["in"], i["out"]) for i in cut["rows"]] == [
        (f * 40, (f + 25) * 40) for f in pulses
    ]
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", library / "review.mp4"]
    raw = subprocess.check_output(
        command
        + [
            "-map",
            "0:v:0",
            "-vf",
            "crop=8:8:40:40",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=400,
    )
    luminance = np.frombuffer(raw, dtype=np.uint8).reshape(frames, 64).mean(axis=1)
    assert np.flatnonzero(luminance > 220).tolist() == pulses
    # Read decoded samples in ten-second blocks, including the tail.
    with subprocess.Popen(
        command + ["-map", "0:a:0", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"],
        stdout=subprocess.PIPE,
    ) as reader:
        audible = []
        for i in range(0, frames, 250):
            block = reader.stdout.read(250 * 1920 * 2)
            levels = np.frombuffer(block, dtype="<i2").astype(float).reshape(250, 1920)
            audible.extend(
                (i + np.flatnonzero((levels**2).mean(axis=1) > 1000000)).tolist()
            )
        padding = reader.stdout.read()
        assert reader.wait(timeout=30) == 0 and len(padding) < 2048
    assert audible == pulses
    return {
        "synthetic": True,
        "frames": frames,
        "audioSamples": seconds * 48000,
        "anchors": len(pulses),
        "pictureAndAudioBinMs": 40,
        "mismatchedBins": 0,
        "cueTimingErrorMs": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--seconds", type=int, default=1500)
    a = parser.parse_args()
    if not __debug__ or not 10 <= a.seconds <= 3300 or a.seconds % 10:
        parser.error(
            "Use normal Python and a multiple of ten seconds from 10 through 3300."
        )
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=a.report.parent) as temp:
        result = exercise(Path(temp), a.seconds)
    result["elapsedSeconds"] = round(time.monotonic() - start, 2)
    with a.report.open("x") as out:
        json.dump(result, out, indent=2)
    print(result)
