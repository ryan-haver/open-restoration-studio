"""Isolated spatial model. One packed RGB frame in, one packed RGB frame out."""

from __future__ import annotations
import hashlib
import importlib.metadata as im
import json
import sys
from pathlib import Path


def describe():
    # Pin the interpreter and declared environment as well as the actual weights.
    packages = {}
    for name in ("torch", "numpy", "opencv-python", "spandrel"):
        dist = im.distribution(name)
        packages[name] = [
            dist.version,
            hashlib.sha256((dist.read_text("RECORD") or "").encode()).hexdigest(),
        ]
    return {"python": sys.version, "packages": packages}


def run(weights, w, h, tw, th):
    import cv2
    import torch
    import numpy as np
    from spandrel import ModelLoader

    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0] < 4608 * 1048576:
        raise RuntimeError("Insufficient available GPU memory")
    state = torch.load(Path(weights), map_location="cpu", weights_only=True)
    model = ModelLoader().load_from_state_dict(state).eval().cuda()
    if model.scale != 4:
        raise ValueError("The registered model must have scale four.")
    if model.supports_half:
        model = model.half()
    tile = 256
    halo = 32
    with torch.inference_mode():
        while data := sys.stdin.buffer.read(w * h * 3):
            source = np.frombuffer(data, dtype=np.uint8).reshape(h, w, 3)
            result = np.empty((4 * h, 4 * w, 3), np.uint8)
            for y in range(0, h, tile):
                for x in range(0, w, tile):
                    top, left = max(0, y - halo), max(0, x - halo)
                    bottom, right = min(h, y + tile), min(w, x + tile)
                    sample = source[top : bottom + halo, left : right + halo].copy()
                    tensor = (
                        torch.from_numpy(sample)
                        .permute(2, 0, 1)
                        .unsqueeze(0)
                        .to("cuda", model.dtype)
                        .div_(255)
                    )
                    enhanced = model(tensor)[0].permute(1, 2, 0)
                    selected = enhanced[
                        (y - top) * 4 : (bottom - top) * 4,
                        (x - left) * 4 : (right - left) * 4,
                    ]
                    result[y * 4 : bottom * 4, x * 4 : right * 4] = (
                        selected.clamp_(0, 1).mul_(255).round_().byte().cpu().numpy()
                    )
            output = cv2.resize(
                result,
                (tw, th),
                interpolation=cv2.INTER_AREA
                if tw <= 4 * w and th <= 4 * h
                else cv2.INTER_LANCZOS4,
            )
            sys.stdout.buffer.write(output.tobytes())
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    if sys.argv[1:] == ["--describe"]:
        print(json.dumps(describe()))
    else:
        run(sys.argv[1], *map(int, sys.argv[2:]))
