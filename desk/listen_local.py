"""Windowed, offline transcription of selected audio. Return unsigned evidence."""

from __future__ import annotations
import hashlib
import importlib.metadata as im
import json
from pathlib import Path
import sys
import wave


def describe():
    items = {}
    for name in ("torch", "safetensors", "numpy", "transformers", "tokenizers"):
        d = im.distribution(name)
        items[name] = [
            d.version,
            hashlib.sha256((d.read_text("RECORD") or "").encode()).hexdigest(),
        ]
    return dict(python=sys.version, packages=items)


def listen(weights, audio, language, dest):
    import torch
    import numpy as np
    from transformers import WhisperForConditionalGeneration, WhisperProcessor

    torch.set_num_threads(3)
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0] < 6200 * 1048576:
        raise RuntimeError("Insufficient GPU memory")
    processor = WhisperProcessor.from_pretrained(weights, local_files_only=True)
    model = WhisperForConditionalGeneration.from_pretrained(
        weights, local_files_only=True, dtype=torch.float16, use_safetensors=True
    )
    model = model.to("cuda").eval()
    results = []
    gaps = []
    with wave.open(str(audio), "rb") as f, torch.inference_mode():
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1, 2, 16000):
            raise ValueError("Expected mono PCM at 16 kHz")
        total = f.getnframes()
        # Read 26-second ownership ranges with two seconds of context on each side.
        # Assign by segment midpoint. Mark ambiguous boundaries for a person.
        for pos in range(0, total, 26 * 16000):
            end = min(total, pos + 26 * 16000)
            left = max(0, pos - 32000)
            right = min(total, end + 32000)
            f.setpos(left)
            pcm = (
                np.frombuffer(f.readframes(right - left), "<i2").astype(np.float32)
                / 32768
            )
            if float(np.max(np.abs(pcm))) < 0.0006:
                gaps.append([left // 16, right // 16, "near-silence"])
                continue
            batch = processor(
                pcm,
                sampling_rate=16000,
                return_tensors="pt",
                return_attention_mask=True,
            )
            output = model.generate(
                input_features=batch.input_features.to(
                    device="cuda", dtype=torch.float16
                ),
                attention_mask=batch.attention_mask.to("cuda"),
                language=language,
                task="transcribe",
                return_segments=True,
                return_timestamps=True,
                num_beams=3,
                do_sample=False,
                condition_on_prev_tokens=False,
                max_new_tokens=400,
            )
            found = 0
            for segment in output["segments"][0]:
                a = max(left, left + round(float(segment["start"]) * 16000))
                b = min(right, left + round(float(segment["end"]) * 16000))
                text = processor.decode(
                    segment["tokens"], skip_special_tokens=True
                ).strip()
                if not text or a >= b or not pos <= (a + b) / 2 < end:
                    continue
                results.append(
                    dict(
                        start=round(a / 16),
                        stop=round(b / 16),
                        source=text,
                        boundary=bool(a < pos or b > end),
                    )
                )
                found += 1
            if not found:
                gaps.append([pos // 16, end // 16, "no recognized line"])
            if len(results) > 6000:
                raise ValueError("Transcription too long")
            print(end, total, flush=True)
    Path(dest).write_text(
        json.dumps(dict(segments=results, review=gaps), ensure_ascii=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--describe"]:
        print(json.dumps(describe()))
    else:
        listen(*sys.argv[1:])
