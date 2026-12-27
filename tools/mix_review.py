"""Build an audition-only bilingual MKV from two aligned WAVs. Never replaces the input."""

from __future__ import annotations

import array
import hashlib
import json
import math
import subprocess
import sys
from argparse import ArgumentParser
from decimal import Decimal
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def probe(path, *opts):
    command = ["ffprobe", "-v", "error", *opts, "-of", "json", str(path)]
    return json.loads(subprocess.check_output(command))


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def wav_samples(path, allowed):
    info = probe(path, "-show_streams")["streams"]
    require(
        path.suffix.lower() == ".wav" and len(info) == 1,
        "Use one clocked PCM WAV per input",
    )
    audio = info[0]
    require(
        audio["codec_name"] in ("pcm_s16le", "pcm_s24le", "pcm_s32le")
        and audio["sample_rate"] == "48000"
        and audio["channels"] in allowed,
        "Expected uncompressed 48 kHz WAV with the specified channels",
    )
    require(audio["time_base"] == "1/48000", "Unexpected sample clock")
    return int(audio["duration_ts"]), audio["channels"]


def packet_table(path):
    info = probe(
        path,
        "-show_packets",
        "-show_entries",
        "packet=stream_index,pts_time,duration_time,data_hash",
        "-show_data_hash",
        "sha256",
    )
    streams = {}
    for p in info["packets"]:
        streams.setdefault(p["stream_index"], []).append(
            (p.get("pts_time"), p.get("duration_time"), p["data_hash"])
        )
    return streams


def db(s):
    level = float(s)
    require(math.isfinite(level) and -60 <= level <= 0, "Set gain between -60 and 0 dB")
    return level


def main(source, voices, bed, dest, voice_db, bed_db):
    require(
        source.suffix.lower() == ".mkv",
        "Use the selected MKV, never a packed comparison movie",
    )
    require(voices.resolve() != bed.resolve(), "The stems must be separate")
    num, _ = wav_samples(voices, (1,))
    samples, channels = wav_samples(bed, (1, 2))
    require(
        samples == num,
        "Conform both stems to file time zero and the complete picture duration",
    )
    streams = probe(source, "-show_streams", "-show_chapters")
    pictures = [x for x in streams["streams"] if x["codec_type"] == "video"]
    tracks = [x for x in streams["streams"] if x["codec_type"] == "audio"]
    require(
        len(pictures) == 1 and tracks,
        "The source needs one picture and at least one audio stream",
    )
    packets = packet_table(source)
    video = packets[pictures[0]["index"]]
    require(
        all(t and length for t, length, _ in video), "A known frame clock is required"
    )
    end = max(Decimal(t) + Decimal(length) for t, length, _ in video)
    require(
        abs(int(end * 48000) - num) <= 48,
        "Wrong cut duration, frame rate or first-picture offset",
    )
    voice_gain, bed_gain = 10 ** (db(voice_db) / 20), 10 ** (db(bed_db) / 20)
    require(
        voice_gain + bed_gain < 0.995,
        "Leave summing headroom. Reduce the voice or bed level.",
    )
    pan = "pan=stereo|c0=c0|c1=c0"
    bed_pan = pan if channels == 1 else "aformat=channel_layouts=stereo"
    graph = (
        f"[1:a:0]{pan},volume={voice_gain:.10f}[dx];"
        f"[2:a:0]{bed_pan},volume={bed_gain:.10f}[me];"
        "[dx][me]amix=inputs=2:normalize=0:duration=longest[mix]"
    )
    dest.mkdir(parents=True, exist_ok=False)
    target = dest / "review.mkv"
    ai = len(tracks)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-copyts",
            "-i",
            str(source),
            "-i",
            str(voices),
            "-i",
            str(bed),
            "-filter_complex",
            graph,
            "-map",
            "0",
            "-map",
            "[mix]",
            "-map_chapters",
            "0",
            "-map_metadata",
            "0",
            "-c",
            "copy",
            f"-c:a:{ai}",
            "flac",
            f"-sample_fmt:a:{ai}",
            "s32",
            f"-metadata:s:a:{ai}",
            "language=eng",
            f"-metadata:s:a:{ai}",
            "title=English audition",
            f"-disposition:a:{ai}",
            "0",
            "-avoid_negative_ts",
            "disabled",
            str(target),
        ],
        check=True,
    )
    checked = probe(target, "-show_streams", "-show_chapters")
    require(
        len(checked["streams"]) == len(streams["streams"]) + 1,
        "Track inventory changed",
    )
    original_count = len(streams["streams"])
    after = packet_table(target)
    for index, rows in packets.items():
        require(
            after[index] == rows, f"Packet timing or payload changed on stream {index}"
        )
    for prior, copy in zip(
        streams["streams"], checked["streams"][:original_count], strict=True
    ):
        require(
            all(
                prior[x] == copy[x] for x in ("codec_name", "codec_type", "disposition")
            ),
            "Original flags changed",
        )
        for tag in ("language", "title"):
            require(
                prior.get("tags", {}).get(tag) == copy.get("tags", {}).get(tag),
                "Original tags changed",
            )
    require(
        streams["chapters"] == checked["chapters"],
        "Chapter boundaries or names changed",
    )
    new = checked["streams"][original_count]
    require(
        new["codec_name"] == "flac"
        and new["channels"] == 2
        and new["tags"]["language"] == "eng"
        and new["disposition"]["default"] == 0
        and Decimal(new["start_time"]) == 0,
        "Wrong mix configuration",
    )
    peak, length = 0, 0
    with subprocess.Popen(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(target),
            "-map",
            f"0:a:{ai}",
            "-f",
            "f32le",
            "-",
        ],
        stdout=subprocess.PIPE,
    ) as process:
        while buf := process.stdout.read(262144):
            values = array.array("f", buf)
            if sys.byteorder != "little":
                values.byteswap()
            length += len(values) // 2
            peak = max(peak, max(values), -min(values))
        require(process.wait() == 0, "Decoded English mix failed")
    require(
        0 < peak < 1 and length == num, "Unexpected silence, clipping or sample count"
    )
    report = {
        "scope": "audition only",
        "source": sha(source),
        "voice": sha(voices),
        "bed": sha(bed),
        "picture_frames": len(video),
        "unchanged_packets": sum(map(len, packets.values())),
        "samples_per_channel": num,
        "voice_db": voice_db,
        "bed_db": bed_db,
        "sample_peak": peak,
        "output": sha(target),
        "requires_listening": True,
    }
    (dest / "verified.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "Verified",
        report["unchanged_packets"],
        "original packets and",
        num,
        "new samples per channel.",
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for label in ("source", "voices", "bed", "destination"):
        parser.add_argument(label, type=Path)
    parser.add_argument("--voice-db", type=db, default=-6.0)
    parser.add_argument("--bed-db", type=db, default=-12.0)
    args = parser.parse_args()
    main(
        args.source, args.voices, args.bed, args.destination, args.voice_db, args.bed_db
    )
