# Qualifying a Studio build

[Planned professional workflows and two-view validation](suite-acceptance.md)

## Decision

Treat each commit as a separate candidate. The automated checks qualify one worker per workspace for a supervised trial. Production also requires an installation rehearsal and editorial acceptance. A real episode, private config, credentials and personal performance samples must remain outside both the repository and hosted CI.

## Evidence produced by the branch

The [workflow](../.github/workflows/qualification.yml) runs on pull requests and pushes to main and the readiness branch. It has three independent jobs. All use generated signals. Only the final job on a qualifying push can request a [GitHub artifact attestation](https://github.com/actions/attest). It receives the reports without checking out or executing repository code. A pull request cannot sign. No job publishes a container to a registry, merges a change or connects to a studio.

| Job | Checks | Evidence |
| --- | --- | --- |
| Checkout | Clean revision before and after, CPU tests without skips, six frame clocks, four frame alignment cases, shot replacement and lossless archive, manual mix and invalidation, worker containment and interruption, English, picture and dub delivery, Chrome journeys, Review recovery, Compose and Kubernetes contracts | checkout.json |
| Media | Prometheus rules firing and recovery, progressive and interlaced charts, telecine, portrait, manual dialogue, three-episode queue and cold restore, separate approval and recall, a 25-minute 4∶3 PAL chart through the Review importer | media.commit, team-report.json and duration.json |
| Images | Digest-pinned Linux amd64 base and hashed Python dependencies, OCI layer readback, [BuildKit](https://docs.docker.com/build/metadata/attestations/) SPDX and provenance for each platform manifest, both Compose services, independent snapshot restore, a fresh kind cluster | Per-role image, SPDX and provenance reports plus containers.json and cluster.json |

### Audit regression checks

Run each check in a disposable workspace. Use the generated practice project for fault tests. Never simulate a disconnect against a live production queue.

| Area | Exercise and pass condition |
|---|---|
| Project setup | Reject a whitespace-only title. Repeating a successful request after restart returns the same IDs. Batch intake still allows a project without an episode. |
| Shared workspace | Open a second tab before setup. Verify that new work appears, searches remain usable and background refresh never replaces an active draft. Check an older workspace with a missing master. Projects and Delivery must agree on its approval status. |
| Picture | Edit the sample length. Confirm the current mode and save suggested cuts. The length remains unsaved and intact. Fail the first queue request and drop the retry response after acceptance. Only one sample job should exist. |
| Timed text | Seek within the second half of a frame and step forward. Compare the mark to the presentation timestamp. Test the last frame, marking out first, missing SRT separators, and fractional rates with a nonzero lead. |
| Delivery | Render the two tracks independently. A 1001–2001 ms cue at 25 fps from zero must cover frames 26 through 50 inclusive. Verify that the frame checks include 25, 26, 50 and 51. Exercise an unrepresentable 120 fps boundary and confirm that only the explicit timing exception permits an SRT-only English ZIP. |
| Voice | Test a stem with 200,000 samples at 24 fps and 200,200 samples at 24000/1001 for 100 frames. Check an exact-fit take and one extra sample. Reaudition after onset changes. |
| Review | Simulate blocked preference reads and writes. Open Review and change the session name. Switch to Easy during a cue loop and stop it by keyboard. |

**Paired runs.** The release suite uses `tests/desk_cases.py --paired` for both Projects journeys. It creates a separate temporary installation for Advanced, then repeats on Easy. The saved evidence names each screen, scenario and view. Screen scenarios describe the test flow. They do not certify every control under all three policies. The conversion exercise restores the backup into a third directory and verifies the archived derivative against its own manifest and the original approval.

**Interface evidence.** The browser tests check the view preference, an unsaved sample change, project search, keyboard navigation, shortcut control, cue looping and recovery. Review checks all four panels at six widths in both views. The development-only axe-core scans run on loopback fixtures for selected Projects and Review screens using WCAG A and AA rule tags through 2.2. Passing these checks leaves human accessibility acceptance open, including assistive technology, zoom, meaningful reading order and instructions.

**Timing evidence.** The extended chart creates a 720 × 576, 25 fps source, one-frame pulses and matching English cues. It checks 37,500 decoded output frames, 72,000,000 samples at 48 kHz and all 150 markers in 40 ms bins. Retain the observed cue error and bin mismatches. The chart measures clock integrity. It cannot judge lip sync, acting, line quality or perceived latency. The separate master tests compare decoded picture and audio.

**Scope of container evidence.** The CI library is synthetic. Kubernetes runs with a read-only fixture library and kind local-path storage using ReadWriteOnce. It exercises the team Secret, gateway header contract, readiness, persistence and a template rollback to revision one. The production Projects manifest keeps ReadWriteOncePod. Validate CSI fencing, volume limits, service ingress, identity, real network policy enforcement and previous-image rollback at the site. The packaged CPU worker does not include model runtimes or weights.

**Reproduction.** Use [the contributor instructions](../CONTRIBUTING.md). Run from a clean checkout. On Windows, add `--browser msedge` to exercise Edge. For extended tests set PYTHONPATH to the checkout, activate the test environment and allocate a new, private scratch directory outside the repository. Use a separate destination for every test. For Linux amd64 Python 3.12, `python -m pip install --require-hashes --only-binary=:all: -r requirements-checks.lock` selects the CI wheel set. Run the following inside the checkout with the parent directory reserved for this purpose.

```sh
python -B tests/picture_cases.py --out ../picture
python -B tests/dialogue_cases.py --out ../dialogue
python -B tests/routing_cases.py --out ../routing
python -B tests/team_recovery.py --report ../team-report.json
python -B tests/long_program.py --report ../duration.json
(cd monitoring && promtool check rules studio.rules.yml && promtool test rules studio.test.yml)
```

The extended checks retain multiple copies of media and can require substantial temporary space. Use the full 1,500 seconds for qualification. Keep the shorter option for development. For the image and cluster rehearsals use an isolated hosted runner. Do not run the cluster driver against an existing cluster.

## Verify before promotion

1. Check the complete commit, job results, subject hashes, enabled codecs, digest and base under review. Require successful jobs from the **same** workflow run. Preserve the reports and run URL outside Git before the seven-day artifact expiry. Record any failed runs and their resolution.
2. Use `gh attestation verify` with the repository, exact source digest and signer workflow as in the final job. The signed statement covers each report and both linux/amd64 manifest digests. The attestation describes the candidate. Keep operator release approval separate. Inspect the package license fields in both inventories, including FFmpeg's build options and any separately provisioned models. Rebuilds may resolve different distribution packages. Requalify any different digest.
3. Keep the approved immutable images and previous known-good images under site custody. CI discards its temporary layers. Compare each intended deployment digest against the approved subject. Rehearse from a verified snapshot before opening access. Render the reviewed references with [the release tool](../tools/release.py), verify the runtime receipts and record which operator authorized promotion. Refuse a missing signature, changed hash, failed check, unidentified build or unsupported media capability.
4. Before an upgrade drain writes and retain independent originals, the matching catalog, verified backups and any browser-only takes. If readiness, identity or media checks fail, stop intake, record the failed revision, restore the preceding compatible image and state into an isolated workspace and repeat the checks. Never allow two writers to open the same workspace.

## Joint commissioning session

Record a private pass, hold or out-of-scope decision for each row with date, build, evidence, exceptions and responsible person. Agree recovery objectives and operating limits before starting.

| Owner | Exercise | Pass condition |
| --- | --- | --- |
| Platform owner | Sign in through the site's private identity gateway, remove a test user, rotate the gateway key, confirm audit export and trigger a test page | Removed identities lose access, alerts reach the correct operator and a separate account can reconstruct the decision |
| Storage owner | Simulate workstation loss, recover the matching library and snapshot on another host, restart and roll back | Compare asset, master and take digests, prove only one writer and measure time and lost edits against agreed limits |
| Picture lead | Inspect a licensed full episode at native rate and target display size in all enabled modes | Check every shot and protected detail, especially distant faces, small lettering, holds, motion boundaries, gradients and interlaced sections. Reject drift or invented features |
| Translation lead | Review a complete episode with a bilingual editor, then play SRT and ASS in a second renderer | Resolve names, honorifics, omissions, timing outliers, signs, speaker changes, shot boundaries and readability |
| Director and mixer | Measure real input latency, change devices, take pickups, recover from a disconnect, compare authorized draft and actor tracks, test withdrawal | Verify performance, original custody, alignment at both ends, dialogue and effects continuity, loudness, consent and recall |
| Model operator | Revalidate the registered model artifacts on the target GPU, interrupt one job, then run sustained batches | Record actual memory peak, throughput, quality decisions and restart behavior. Unavailable providers must hold affected stages |
| Independent approver | Inspect playback on two systems and correct a signed edit | Prior link is revoked, downstream holders acknowledge recall, new approval references the exact replacement |
| Accessibility lead | Keyboard-only and screen-reader review, zoom, narrow displays and recovery after mistakes | Users can identify the active cut, save location and next action without developer assistance |

Use the [original acceptance matrix](enterprise-readiness.md) for the detailed editorial and capacity requirements and [operations guide](operations-alerts.md) for incident handling.
