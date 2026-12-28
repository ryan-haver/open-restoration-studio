"""Generate disposable test signals and prove import, alignment and mix behavior."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

app = Path(__file__).resolve().parents[1]
box = Path(os.environ["STUDIO_QA_OUT"]).resolve(strict=True)
if not __debug__:
    raise RuntimeError("Run tests with assertions enabled")


def readj(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, indent=2)


loc = box / "synthetic-AV"
loc.mkdir(exist_ok=False)
tools = app / "tools"


def probe(p):
    fields = "stream=codec_type,start_time,duration,nb_frames,avg_frame_rate"
    v = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", fields, "-of", "json", p]
        )
    )
    return {
        row["codec_type"]: {
            k: x for k, x in row.items() if k not in ["codec_type", "avg_frame_rate"]
        }
        for row in v["streams"]
    }


srt = loc / "test.srt"
srt.write_text(
    "1\n00:00:01,010 --> 00:00:01,990\nSample.\n\n"
    "2\n00:00:02,100 --> 00:00:02,900\nOther line.\n\n"
    "3\n00:00:03,000 --> 00:00:03,900\nSample again.\n\n",
    encoding="utf-8-sig",
)
cases = []
for label, rate, vd, offset, ad in [
    ("exact", "25", 4, 0, 4),
    ("gap", "25", 4, 0, 4),
    ("short", "25", 4, 0, 1),
    ("delayed", "25", 4, 0.8, 3.2),
    ("fractional", "24000/1001", 4.004, 0, 4.004),
    ("long", "25", 4, 0, 7),
]:
    f = loc / (label + ".mkv")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=duration={vd}:size=320x240:rate={rate}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=803:sample_rate=48000:duration={ad}",
            "-af",
            (
                "aselect='not(between(t,1.5,2.0))'"
                if label == "gap"
                else f"asetpts=PTS+{offset}/TB"
            ),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "ultrafast",
            "-g",
            "12",
            "-c:a",
            "pcm_s16le",
            str(f),
        ],
        check=True,
    )
    out = loc / label
    t = subprocess.run(
        [
            sys.executable,
            "-B",
            str(tools / "import_cut.py"),
            str(f),
            str(out),
            "--key",
            "E001",
            "--title",
            "QA Cut",
            "--language",
            "Test",
            "--project",
            "Audit",
            "--english",
            str(srt),
        ],
        check=False,
        capture_output=True,
    )
    case = {
        "test": label,
        "video_seconds": vd,
        "audio_seconds": ad,
        "offset": offset,
        "source": probe(str(f)),
        "accepted": not t.returncode,
    }
    if t.returncode:
        case["reason"] = (
            t.stderr.decode(errors="replace").strip().splitlines()[-1][:120]
        )
    else:
        entry = readj(out / "catalog.json")["catalog"]["items"][0]
        case["output"] = probe(str(out / "review.mp4"))
        case["clock_ms"] = entry["duration"]
        case["first_waveform_bin"] = next(
            (a for a, b in enumerate(entry["waveform"]) if b > 5), None
        )
        case["declared_verify"] = not subprocess.run(
            [
                sys.executable,
                "-B",
                str(app / "studio.py"),
                "--library",
                str(out),
                "--verify",
            ],
            capture_output=True,
            check=False,
        ).returncode
    if label in ("short", "long", "gap"):
        assert (
            t.returncode
            and (
                "Audio gap or overlap"
                if label == "gap"
                else "Audio and picture ends differ"
            )
            in case["reason"]
        ), case
        assert not (out / "catalog.json").exists()
    else:
        assert not t.returncode and case["declared_verify"], case
        if label == "delayed":
            assert abs(case["first_waveform_bin"] - 20) <= 1
    cases.append(case)
    print(
        label,
        case.get("reason"),
        case.get("output", {}),
        case.get("declared_verify"),
        case.get("first_waveform_bin"),
        flush=True,
    )
dump(box / "av-results.json", cases)


out = box / "synthetic-AV"
for name, rate, dur, count, offset in [
    ("pal", "25", 8, 200, 0),
    ("pal30", "25", 8, 200, 0.030),
    ("film", "24000/1001", 8.008, 192, 0),
    ("zero30", "25", 8, 200, 0.03),
    ("zero200", "25", 8, 200, 0.2),
]:
    # Each column encodes one bit of the frame index. Test stimuli only, no input footage.
    started = name.startswith("zero")

    def marker(k):
        line = b"".join(bytes([235 if k & (1 << i) else 16]) * 40 for i in range(8))
        return line * 240 + b"\x80" * (320 * 120)

    src = out / (name + ".mkv")
    cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "rawvideo",
        "-video_size",
        "320x240",
        "-pixel_format",
        "yuv420p",
        "-framerate",
        rate,
        "-i",
        "pipe:0",
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=sample_rate=48000:channel_layout=mono:duration={dur + offset if started else dur}",
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-preset",
        "ultrafast",
        "-crf",
        "8",
        "-g",
        "12",
        "-bf",
        "0",
        "-c:a",
        "pcm_s16le",
    ]
    cmd += (
        [
            "-vf",
            f"settb=1/1000,setpts=PTS+{round(offset * 1000)}",
            "-enc_time_base:v",
            "1/1000",
            "-fps_mode",
            "passthrough",
        ]
        if started
        else ["-output_ts_offset", str(offset)]
    )
    cmd.append(str(src))
    subprocess.run(cmd, input=b"".join(marker(k) for k in range(count)), check=True)
    dest = out / name
    subprocess.run(
        [
            sys.executable,
            "-B",
            str(app / "tools/import_cut.py"),
            str(src),
            str(dest),
            "--key",
            "E001",
            "--title",
            "Frame ruler",
            "--language",
            "Test",
            "--project",
            "Audit",
            "--english",
            str(out / "test.srt"),
        ],
        check=True,
    )
    desc = readj(dest / "catalog.json")["catalog"]["items"][0]
    print(name, desc["pts"], desc["fps"])
    assert desc["stop"] == count and desc["pts"] == round(offset * 1000)
    # Independent full decode of the imported proxy to validate every calibration bar.
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-i",
            str(dest / "review.mp4"),
            "-an",
            "-vf",
            "scale=8:1:flags=neighbor,format=gray",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    assert len(raw) == count * 8
    assert [
        sum((int(x > 127) << j) for j, x in enumerate(raw[k : k + 8]))
        for k in range(0, len(raw), 8)
    ] == list(range(count))


dest = box / "audio-mux"
dest.mkdir(exist_ok=False)
source = box / "synthetic-AV" / "exact.mkv"
before = sha(source.read_bytes())
for name, freq, channels, seconds in [
    ("voice", 410, 1, 4),
    ("bed", 855, 2, 4),
    ("short", 410, 1, 3),
    ("shortbed", 855, 2, 3),
]:
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=sample_rate=48000:frequency={freq}:duration={seconds}",
            "-ac",
            str(channels),
            "-c:a",
            "pcm_s24le",
            str(dest / (name + ".wav")),
        ],
        check=True,
    )
result = {}
for label, v, b in [
    ("aligned", "voice", "bed"),
    ("unequal", "short", "bed"),
    ("wrongDuration", "short", "shortbed"),
]:
    current = dest / label
    test = subprocess.run(
        [
            sys.executable,
            "-B",
            app / "tools/mix_review.py",
            source,
            dest / (v + ".wav"),
            dest / (b + ".wav"),
            current,
        ],
        capture_output=True,
        check=False,
    )
    result[label] = {
        "code": test.returncode,
        "newFile": (current / "review.mkv").exists(),
    }
    if test.returncode:
        result[label]["reason"] = (
            test.stderr.decode(errors="replace").strip().splitlines()[-1][:130]
        )
    else:
        result[label]["verification"] = readj(current / "verified.json")
        details = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_type,codec_name:stream_disposition=default:stream_tags=language",
                    "-of",
                    "json",
                    str(current / "review.mkv"),
                ]
            )
        )
        result[label]["streams"] = details["streams"]
result["source_unchanged"] = before == sha(source.read_bytes())
assert result["source_unchanged"]
assert all(
    (r["code"] == 0) == (r["newFile"]) == (label == "aligned")
    for label, r in result.items()
    if label != "source_unchanged"
)
dump(box / "mux-results.json", result)
