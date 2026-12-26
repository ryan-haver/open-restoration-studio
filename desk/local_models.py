"""Optional offline workstation providers. Only an operator can provision adapters."""

from __future__ import annotations
import os
from pathlib import Path
from . import providers as api
from .core import require, read

VOICE_ID = "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"
BANK_ID = "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"
ASR_ID = "a8e94b85976e5864ba3e9525c7e6c83b2a1eca42d4b797a0c7c24d778e40fd95"
TEXT_ID = "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"
PRESETS = (
    "af_heart",
    "af_bella",
    "af_sarah",
    "af_nicole",
    "am_adam",
    "am_eric",
    "am_michael",
    "am_liam",
    "bf_alice",
    "bf_emma",
    "bf_isabella",
    "bf_lily",
    "bm_daniel",
    "bm_george",
    "bm_lewis",
)
LANGUAGES = {
    "yue": "Cantonese",
    "zh": "Mandarin",
    "ja": "Japanese",
    "ko": "Korean",
    "en": "English",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
}
WEIGHTS = {
    "whisper": ("listen_local.py", ASR_ID),
    "qwen": (None, TEXT_ID),
    "kokoro": ("speak_local.py", VOICE_ID),
}


def authentic(config):
    script, sha = WEIGHTS[config["key"]]
    files = config["files"]
    require(
        config["script"] == script and files["weight"]["sha"] == sha,
        "This adapter does not match the registered local checkpoint.",
    )
    if config["key"] == "kokoro":
        require(
            files["bank"]["sha"] == BANK_ID, "Voice bank does not match this release."
        )


def provision(lab, key):
    if key == "whisper":
        root = lab / "subtitles" / "models" / "whisper-large-v3"
        items = {
            p.name: p
            for p in root.iterdir()
            if p.suffix in (".json", ".txt", ".safetensors")
        }
        items["weight"] = items.pop("model.safetensors")
        index = read(root.with_suffix(".json"))
        require(
            index["revision"] == "06f233fe06e710322aca913c1bc4249a0d71fce1",
            "Verify the Whisper release.",
        )
        cfg = api.register(
            key,
            api.binary(lab),
            "listen_local.py",
            lab,
            items,
            "Whisper large-v3 · source transcription",
        )
        for meta in cfg["files"].values():
            name = Path(meta["path"]).name
            require(
                index["files"][name] == [meta["size"], meta["sha"]],
                "Verify the installed speech files.",
            )
    elif key == "qwen":
        exe = (
            lab
            / "llama"
            / ("llama-completion.exe" if os.name == "nt" else "llama-completion")
        )
        files = {
            "weight": lab / "vision" / "Qwen3.5-9B-Q4_K_M.gguf",
            "adapter": api.AI_HOME / "translate_local.py",
        }
        files.update(
            {
                p.name: p
                for p in exe.parent.iterdir()
                if p.is_file() and (p.suffix == ".dll" or ".so" in p.name)
            }
        )
        cfg = api.register(
            key, exe, None, lab, files, "Qwen3.5 9B Q4_K_M · English draft"
        )
    elif key == "kokoro":
        home = lab / "studio-voice"
        exe = home / ("env/Scripts/python.exe" if os.name == "nt" else "env/bin/python")
        cfg = api.register(
            key,
            exe,
            "speak_local.py",
            lab,
            {"weight": home / "kokoro-v1.0.onnx", "bank": home / "voices-v1.0.bin"},
            "Kokoro ONNX 1.0 · English presets",
        )
    else:
        raise ValueError("Unsupported provider")
    authentic(cfg)
    return cfg


def checked(spec, key):
    d = spec["episode"]["draft"]
    require(
        d["mode"] != "manual", "Select a local AI mode before requesting this provider."
    )
    cfg = spec["providers"].get(key)
    requested = d.get("adapterIds", {}).get(key)
    api.verify(cfg, requested)
    authentic(cfg)
    return cfg


def choose(st, d, key):
    require(d["mode"] != "manual", "This step requires AI-assisted or Automated mode.")
    cfg = st.providers.get(key)
    require(
        cfg and api.available(cfg),
        "The selected local adapter is unavailable. Check installation or prepare this material manually.",
    )
    authentic(cfg)
    d.setdefault("adapterIds", {})[key] = cfg["identity"]
    return cfg["identity"]
