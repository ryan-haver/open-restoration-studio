"""Explicit local adapters. A project never supplies a path, process or model."""

from __future__ import annotations
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import threading
from .core import (
    APP,
    Problem,
    digest,
    fingerprint,
    ownership,
    read,
    require,
    require_file,
)

AI_HOME = APP / "desk"
SPATIAL = {
    "anime6b": (
        "RealESRGAN_x4plus_anime_6B.pth",
        "f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da",
    ),
    "animevideo": (
        "realesr-animevideov3.pth",
        "b8a8376811077954d82ca3fcf476f1ac3da3e8a68a4f4d71363008000a18b75d",
    ),
}
SUPPORTED = set(SPATIAL) | {"whisper", "kokoro", "qwen"}
GPU_MIN_MIB = {**dict.fromkeys(SPATIAL, 4608), "whisper": 6200, "qwen": 9600}


def environment():
    return dict(
        os.environ,
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_DATASETS_OFFLINE="1",
        CUDA_VISIBLE_DEVICES="0",
        TOKENIZERS_PARALLELISM="false",
        DO_NOT_TRACK="1",
    )


def binary(lab):
    return lab / (
        "venv-sage/Scripts/python.exe" if os.name == "nt" else "venv-sage/bin/python"
    )


def description(executable, script):
    try:
        return json.loads(
            subprocess.check_output(
                [str(executable), "-I", "-B", str(script), "--describe"],
                env=environment(),
                timeout=60,
                stdin=subprocess.DEVNULL,
            )
        )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise Problem(
            "The local provider runtime is unavailable. Check its installation."
        ) from exc


def register(kind, exe, script, lab, files, reference):
    require(
        kind in SUPPORTED and exe.is_file() and lab.is_dir(),
        "Check the local provider location.",
    )
    manifest = {}
    for name, path in files.items():
        require(path.is_file(), "Install the selected weights first.")
        manifest[name] = {
            "path": str(path),
            "size": path.stat().st_size,
            "sha": digest(path),
        }
    script_path = AI_HOME / script if script else None
    config = dict(
        key=kind,
        executable=str(exe),
        python_hash=digest(exe),
        device=str(lab),
        script=script,
        backend=digest(script_path) if script else None,
        runtime=description(exe, script_path) if script else {},
        files=manifest,
        reference=reference,
    )
    return config | {"identity": fingerprint(config)}


def spatial(lab, name):
    filename, sha = SPATIAL[name]
    entry = register(
        name,
        binary(lab),
        "neural.py",
        lab,
        {"weights": lab / "ComfyUI" / "models" / "upscale_models" / filename},
        "Real-ESRGAN spatial 4x",
    )
    require(
        entry["files"]["weights"]["sha"] == sha,
        "Unexpected spatial weights. Check the lab release.",
    )
    return entry


def configured(path):
    if path is None:
        return {}
    payload = read(path)
    require(
        type(payload) is dict and payload.get("schema") == 1,
        "Choose a local provider manifest.",
    )
    configs = payload["providers"]
    for kind, m in configs.items():
        require(
            kind in SUPPORTED
            and m["key"] == kind
            and m["identity"]
            == fingerprint({k: v for k, v in m.items() if k != "identity"}),
            "The local provider configuration changed. Provision it again.",
        )
    return configs


def describe(configs):
    public = {}
    for name, cfg in configs.items():
        public[name] = {
            "identity": cfg["identity"],
            "reference": cfg["reference"],
            "available": available(cfg),
        }
    return public


def available(cfg):
    try:
        return (
            Path(cfg["executable"]).is_file()
            and Path(cfg["device"]).is_dir()
            and (
                not cfg["script"]
                or ((AI_HOME / cfg["script"]).is_file()
                and digest(AI_HOME / cfg["script"]) == cfg["backend"])
            )
            and all(
                Path(item["path"]).stat().st_size == item["size"]
                for item in cfg["files"].values()
            )
        )
    except OSError:
        return False


def verify(cfg, identity):
    require(
        cfg and identity == cfg["identity"] and available(cfg),
        "The chosen local provider is missing or changed. Verify the installation and choose again.",
    )
    require_file(Path(cfg["executable"]), cfg["python_hash"])
    if cfg["script"]:
        script = AI_HOME / cfg["script"]
        require_file(script, cfg["backend"])
        require(
            description(cfg["executable"], script) == cfg["runtime"],
            "Provider runtime changed. Review and provision it again.",
        )
    for item in cfg["files"].values():
        require_file(Path(item["path"]), item["sha"])


def vram(minimum):
    try:
        free = subprocess.check_output(
            [
                "nvidia-smi",
                "--id=0",
                "--query-gpu=memory.free",
                "--format=csv,noheader,nounits",
            ],
            stdin=subprocess.DEVNULL,
            timeout=10,
        )
        measured = int(free.strip())
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise Problem(
            "Cannot measure GPU 0. Check the local NVIDIA installation."
        ) from exc
    require(
        measured >= minimum,
        f"GPU 0 has {measured:,} MiB free. Release other jobs and retry with {minimum:,} MiB available.",
    )
    return measured


def capacity(configs):
    """On-demand sample only. Workers take the device lock and remeasure at use."""
    registered = {k: v for k, v in GPU_MIN_MIB.items() if k in configs}
    free = None
    if registered:
        try:
            free = vram(0)
        except Problem:
            pass
    return {"freeMiB": free, "minimumMiB": registered}


@contextmanager
def device(configs):
    labs = {Path(cfg["device"]) for cfg in configs}
    require(
        len(labs) == 1, "Configure one shared device lock for all selected providers."
    )
    with ownership(labs.pop(), "gpu.lock"):
        yield


class SpatialSession:
    """One process and model at a time, reused across adjacent shots."""

    def __init__(self, spec, requirements, source, target):
        self.requirements = requirements
        self.configs = spec["providers"]
        self.source = source
        self.target = target
        self.proc = self.selected = self.lock = None
        self.measured = {}
        require(
            not requirements or spec["episode"]["draft"]["mode"] != "manual",
            "Manual mode cannot use a model.",
        )

    def __enter__(self):
        for name, identity in self.requirements.items():
            require(name in SPATIAL, "Select a registered picture model.")
            config = self.configs.get(name)
            verify(config, identity)
            require(
                config["files"]["weights"]["sha"] == SPATIAL[name][1]
                and config["script"] == "neural.py",
                "Wrong spatial model.",
            )
        if self.requirements:
            self.lock = device([self.configs[name] for name in self.requirements])
            self.lock.__enter__()
        return self

    def stop(self, fail=False):
        proc = self.proc
        if proc is None:
            return
        try:
            if fail and proc.poll() is None:
                proc.kill()
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            try:
                code = proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
                code = -1
            require(
                fail or code == 0,
                "The local model stopped unexpectedly. Check memory and retry.",
            )
        finally:
            proc.stdout.close()
            self.proc = self.selected = None

    def __exit__(self, kind, value, tb):
        try:
            self.stop(kind is not None)
        finally:
            if self.lock:
                self.lock.__exit__(kind, value, tb)

    def enhance(self, name, image):
        require(name in self.requirements, "Choose the model before processing.")
        if self.selected != name:
            self.stop()
            self.measured[name] = vram(GPU_MIN_MIB[name])
            model = self.configs[name]
            self.proc = subprocess.Popen(
                [
                    model["executable"],
                    "-I",
                    "-B",
                    AI_HOME / "neural.py",
                    model["files"]["weights"]["path"],
                    *map(str, (*self.source, *self.target)),
                ],
                env=environment(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
            self.selected = name
        proc = self.proc
        expired = threading.Event()

        def timeout():
            expired.set()
            if proc.poll() is None:
                proc.kill()

        timer = threading.Timer(180, timeout)
        timer.daemon = True
        timer.start()
        try:
            proc.stdin.write(image)
            proc.stdin.flush()
            size = self.target[0] * self.target[1] * 3
            buf = proc.stdout.read(size)
            require(
                not expired.is_set() and len(buf) == size,
                "The local model returned an incomplete frame. Check memory and retry.",
            )
            return buf
        except OSError as exc:
            raise Problem(
                "The local model stopped. Check available memory and retry."
            ) from exc
        finally:
            timer.cancel()
