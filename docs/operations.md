# Operating Restoration Studio

[Quick start](../README.md) · [Operator walkthrough](projects.md)

Run commands from the checkout with the application virtual environment active. Run `python -B -m desk.features` to inspect local capabilities. Check the installed FFmpeg build for the codecs, filters and DVD support needed for the source. Keep originals read-only and preserve a separate verified copy.

See [worker alerts, audit and recall](operations-alerts.md) for supervised operation and [qualification](qualification.md) for testing a candidate.

## Private workspace

| Path relative to checkout | Use |
| --- | --- |
| `../production/` | Projects workspace, including the default inbox. Budget space for decoded references, revisions, renders and delivery copies. |
| `../projects.local.json` | Optional desktop settings. The supported keys are an absolute `inbox` directory and a Boolean `providers` switch. |
| `../providers.local.json` | Optional registration of local model environments. Keep this private. |
| `../library/` | Optional review catalog and its playback media. |
| `../work/` | Standalone Review ledger including explicit Studio audio saves. Use [Save to Studio](studio-rollout.md) or a portable export before clearing browser data. Embedded Review uses the Projects workspace. |

Use a separate directory for each installation. Point the inbox only at an existing media directory outside the source tree. Never point it at your home directory, a drive root, a shared secret store or a backup. On Windows, **Open Projects.cmd** runs the desktop launcher. For custom storage, inspect `python -B projects.py --help` and use explicit paths without `--workstation`.

## Review a locked cut

Use a progressive constant-rate reference with the desired performance on the first audio track. Pick a fresh destination. Supply your own files at the example paths. Omit the English flag for a picture-only comparison.

```sh
python -B tools/import_cut.py ../intake/reference.mkv ../library --key E001 --title "First cut" --project "Demo" --language English --english ../intake/english.srt
python -B studio.py --library ../library --verify
python -B studio.py --library ../library --state ../work --desktop --open
```

Open [Review](http://127.0.0.1:8776/). Use `--variant LABEL MOVIE` on import to add a synchronized comparison. Verify start, middle, final frame and lip sync independently. Keep the original catalog and ledger together. Use Studio exports for notes and decisions. Only transfer notes between editions after checking anchors.

## Optional inference

The manual workspace works offline after installation. Adapters expect existing local tools and matching files. No automatic model download occurs. Check the expected digests and runtime layout in [providers.py](../desk/providers.py) and [local_models.py](../desk/local_models.py).

| Option | Files relative to the separate model directory |
| --- | --- |
| anime6b, animevideo | Python environment in `venv-sage` with PyTorch, OpenCV, NumPy and Spandrel. Place the selected Real-ESRGAN weights in `ComfyUI/models/upscale_models/`. |
| whisper | Same environment with speech dependencies, `subtitles/models/whisper-large-v3/` and the matching sibling revision JSON. |
| qwen | Local llama.cpp Windows runtime in `llama/` and the expected GGUF in `vision/`. |
| kokoro | Dedicated environment in `studio-voice/env/` with the Windows voice requirements, ONNX model and voice bank in `studio-voice/`. |

For example, after installing the matching spatial runtime and weights, register one adapter.

```sh
python -B tools/provision_projects.py --lab ../models --output ../providers.local.json --enable anime6b
```

Set `{"providers": true}` in the sibling `projects.local.json`, restart the desktop launcher and inspect **? → Local tools**. Run a short sample first. Do not share the GPU with other jobs during processing. Preserve a conventional comparison and check faces and fine detail in motion. Review every translation against the selected performance. Record permission for each voice and use before generation.

## Backup and recovery

Stop Projects before copying state. Use a new bundle name and a separate backup location with sufficient free space. For an external inbox include the matching `--inbox` argument. Preserve external sources independently.

```sh
python -B tools/workspace_snapshot.py create --production-root ../production --bundle ../studio-backup.zip
python -B tools/workspace_snapshot.py verify --bundle ../studio-backup.zip
```

Keep the reported SHA-256 in a separate trusted location. Use `python -B tools/workspace_snapshot.py restore --help` to restore into a fresh destination with that hash. Verify sources, clocks and approvals before resuming. Review has its own ledger backup command, `python -B studio.py --state ../work --backup ../reviews.sqlite3`. Never overwrite the last known-good copy.

## Containers

Use Compose for a separate manual workspace on a trusted host. Stop any desktop instance on the same port first. The default Linux amd64 builds use a digest-pinned Python 3.12 base and hashed wheels. Qualify any change to `STUDIO_BASE_IMAGE` separately. System packages may change between builds, so retain the exact tested image and inventory.

```sh
docker compose -f compose.projects.yaml --profile production config
docker compose -f compose.projects.yaml --profile production up --build -d
```

Open [Projects](http://127.0.0.1:8777/). The named volume stores production data. Back it up before updating. Stop with `docker compose -f compose.projects.yaml --profile production stop`. Avoid removing the volume. Use the optional [inbox overlay](../compose.projects-inbox.yaml) only with a dedicated read-only source directory. [Review Compose](../compose.yaml) requires a prepared library.

The [Kubernetes manifests](../k8s/) are starting points. Configure immutable images, matching identities, private access, persistent volumes, permissions and backups for the target cluster. Use one writer per workspace. Verify readiness and recovery in isolation before connecting production data. A schema check alone cannot verify storage or runtime behavior.
