"""Build the small, synthetic intake and dry recording kit outside the checkout."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

def build(destination):
    from desk import media, practice
    from desk.core import require

    dest = destination.resolve()
    require(not dest.is_relative_to(ROOT) and dest.parent.is_dir() and not destination.is_symlink(),
            "Choose a new private directory outside this checkout.")
    dest.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        scratch = Path(temp)
        (scratch / "receiving").mkdir()
        source = scratch / "sample.mkv"
        source.write_bytes(practice.build(scratch))
        movie = dest / "chart.mkv"
        media.ff("-i", source, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=6",
                 "-map", "0:v", "-map", "1:a", "-map", "0:a", "-c:v", "copy",
                 "-c:a", "pcm_s16le", "-t", "6", movie)
        def samples(path, channel):
            return media.ff("-i", path, "-map", f"0:a:{channel}", "-f", "s16le", "-")
        clicks = samples(movie, 1)
        silence = samples(movie, 0)
        require(len(clicks) == len(silence) == 576000 and not any(silence)
                and clicks == samples(source, 0) and any(clicks), "Soundtrack mismatch.")
        media.ff("-f", "lavfi", "-i", "sine=f=600:r=48000:d=0.6,afade=t=out:st=0.55:d=0.05",
                 "-c:a", "pcm_s24le", dest / "dry.wav")
        (dest / "chart.srt").write_bytes(practice.CUES)
        hashes = {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                  for f in (movie, dest / "chart.srt", dest / "dry.wav")}
        (dest / "checksums.json").write_text(json.dumps(hashes, indent=2)+"\n", encoding="utf8")
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    try:
        print(json.dumps(build(parser.parse_args().destination), indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
