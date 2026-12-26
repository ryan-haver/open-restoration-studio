"""Private stock-voice runtime. No cloning, network service or path from a client."""

from __future__ import annotations
import hashlib
import importlib.metadata as im
import json
import sys
from pathlib import Path
import wave


def describe():
    items = {}
    for name in (
        "kokoro-onnx",
        "espeakng-loader",
        "numpy",
        "onnxruntime",
        "phonemizer",
    ):
        d = im.distribution(name)
        items[name] = [
            d.version,
            hashlib.sha256((d.read_text("RECORD") or "").encode()).hexdigest(),
        ]
    return dict(python=sys.version, packages=items)


def synthesize(model, voices, request):
    import numpy as np
    from kokoro_onnx import Kokoro

    session = Kokoro(model, voices)
    items = json.loads(Path(request).read_bytes())
    for i, item in enumerate(items):
        preset = item["preset"]
        if len(item["line"]) > 500 or not 0.8 <= item["pace"] <= 1.2:
            raise ValueError("Invalid voice direction")
        audio, sr = session.create(
            item["line"],
            voice=preset,
            speed=item["pace"],
            lang="en-gb" if preset.startswith("b") else "en-us",
            trim=True,
        )
        if (
            not 12000 <= sr <= 96000
            or not 0 < len(audio) <= sr * 100
            or not np.all(np.isfinite(audio))
        ):
            raise ValueError("Invalid output")
        dest = Path(request).parent / f"voice-{i}.wav"
        if dest.exists():
            raise ValueError("Existing take")
        with wave.open(str(dest), "wb") as f:
            f.setparams((1, 2, sr, 0, "NONE", "NONE"))
            f.writeframes(
                np.rint(np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
            )
        print(i, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--describe"]:
        print(json.dumps(describe()))
    else:
        synthesize(*sys.argv[1:])
