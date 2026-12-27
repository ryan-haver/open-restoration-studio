# Contributing

Keep patches focused. Describe the user-visible change, include a regression test and explain how to reproduce it using generated signals. Preserve the original timing, reversible edits and explicit operator decisions.

## Run the checks

Start with the [desktop prerequisites](README.md) and activate the virtual environment. Use Node.js 22 or newer. Choose a new output name outside the checkout for every run.

```sh
python -m pip install -r requirements-checks.txt
npm ci
python -B tests/check_checkout.py --out ../studio-checks
```

Add `--browser chrome` or `--browser chrome msedge` for installed browsers and `--profiles` for Docker Compose and Kubernetes validation. For a release candidate run `python -B tests/check_checkout.py --suite --out ../release-checks`. This requires clean Git state, Chrome by default, Compose and the Kubernetes schema validator. It includes Review playback and recovery, a single-shot replacement with byte-identical neighbors, lossless archiving and a manual two-line mix. These use generated fixtures and require no model downloads. To run Review separately use the command below. See the [enterprise readiness plan](docs/enterprise-readiness.md) for required evidence and remaining limitations.

```sh
python -B tests/acceptance.py --output ../review-checks --browsers chrome
```

Review the check receipt and logs privately. Verify sync and rendering in motion for changes to picture, sound or timing.

The [qualification workflow](docs/qualification.md) also runs extended checks on generated media and isolated service images. Keep the hash locks in sync with dependency pins.

## Before sending a pull request

Use small synthetic fixtures. Keep real projects, uploaded files, model weights, transcripts, credentials, operator details, private paths, logs and screenshots out of Git. Inspect every staged path and diff. Run a redacted secret scan such as `gitleaks git --staged --redact .`. Report sensitive issues through [private reporting](SECURITY.md).

Submit only code and documentation you have permission to contribute under the [project license](LICENSE).
