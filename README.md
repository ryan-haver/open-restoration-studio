# Restoration Studio

Self-hosted tools for restoring video, timing subtitles and recording a dub against the same picture. Start with a six-second practice project. Bring your own media when you are ready.

[Walkthrough](docs/projects.md) · [Operations and deployment](docs/operations.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Release checks](docs/qualification.md) · [Human testing](docs/human-testing.md) · [MVP checklist](docs/mvp-release.md) · [Product plan](docs/product-plan.md)

## Try it locally

Use Python 3.12, FFmpeg and FFprobe on PATH, and a recent Chrome or Edge browser. Choose a new private parent directory with room for working video. The default workspace is a sibling of the checkout. Use separate parent directories for separate installations.

```sh
git clone https://github.com/ryan-haver/open-restoration-studio.git
cd open-restoration-studio
python -m venv .venv
```

On Windows in PowerShell

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-projects.txt
.\.venv\Scripts\python.exe -B projects.py --desktop --workstation --open
```

On Linux

```sh
.venv/bin/python -m pip install -r requirements-projects.txt
.venv/bin/python -B projects.py --desktop --workstation --open
```

Open [Projects](http://127.0.0.1:8777/), choose **Try a sample** and select **Open practice project**. Build the reference, inspect the cuts, load the practice subtitles and verify the exported movie. The three flashes, clicks and captions let you check timing by eye and ear. Choose **? → Quit projects** to stop the desktop service.

## How you can work

Start in **Easy** for guidance at each step. **Advanced** shows a denser workspace, live project counts and source details. Both views have the same subtitle navigation, filtering and looping controls. Switch views without submitting edits. Use **Ctrl+K** or **Command+K** in Projects to find an episode.

Choose how much work to automate separately when creating a project.

| Mode | What the operator does |
| --- | --- |
| Manual | Set cuts, compare conventional treatments, write subtitles, record performances and review the mix. No models required. |
| AI-assisted | Request individual local treatments, transcripts, translations or voice drafts. Compare each result against the reference. |
| Automated | Confirm a processing recipe. The queue runs until it needs a decision. Review the picture, wording, performances and delivery before approval. |

**Projects** is the main workspace. **Review** is an optional second service for locked cuts, frame notes, subtitle checks and take comparisons. See [operations](docs/operations.md) for the review importer, provider setup, backups and container profiles.

Start on one trusted workstation. In Review, choose **Studio audio → Save to Studio** to preserve takes outside the browser. Keep separate copies of your originals. The [rollout guide](docs/studio-rollout.md) covers optional team roles behind a private identity gateway, worker health and release checks. Qualify each installation before shared use.

## License and content

Restoration Studio is distributed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE). Dependencies and third-party binaries retain their own licenses. See [third-party software](THIRD_PARTY.md).

This repository contains application code, documentation and tests using generated signals. It includes no episode library, project history, voice recordings or model weights. Bring media, models and performances you are authorized to use. Keep those assets and your project records outside the checkout.
