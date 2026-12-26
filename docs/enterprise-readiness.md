# Enterprise readiness and acceptance plan

**Decision for the first public release** — Use a private, single-operator workstation for supervised pilots. Hold shared production, unattended delivery and high-availability claims. Keep original media and independently verified backups under separate custody.

The assessment covers the public application at `04cdb4a` and two additional synthetic regressions in this checkout. The target is a self-hosted studio where multiple people work on the same series, permissions are attributable, and losing a workstation or worker does not lose an approved performance. A dedicated workstation remains a useful deployment option.

**After this baseline** — The [rollout guide](studio-rollout.md) tracks implemented recording recovery, gateway roles, operational gauges, digest rendering and the combined qualification command. The gaps below describe the original release and the remaining site acceptance work.

See [qualification](qualification.md) for current automated checks, limits and the joint commissioning plan. See [alert response](operations-alerts.md) for operational duties.

## What has actually been exercised

| Evidence | Result | Remaining boundary |
| --- | --- | --- |
| Release checkout | The original clean checkout passed 11 groups. Projects exercised 40 practice and 135 project layouts in Chrome. CPU checks include six clocks, worker interruption and picture, English and dub deliveries. | Layouts exercise different states of the same application. The series test uses 78 entries. No full episodes were processed for that test. |
| Additional [Review suite](../tests/acceptance.py) on Windows with Chrome | Eight browser scenarios and a recovery rehearsal passed. Recovery reported 603 notes, byte-identical restored audio and five viewport widths. The media tests exercised shifted starts, fractional rates, invalid durations, seek positions and mix lengths. | Synthetic files, local servers and browser profiles. The client still needs an export of browser-held takes to move them elsewhere. |
| New [anamorphic regression](../tests/test_pal_review.py) | Six seconds of progressive MPEG-2 at 720 × 576, 25 fps and 16∶15 sample aspect. The square-pixel proxy kept 4∶3 display, 150 frames and matching flash, click and SRT starts at 400, 2,400 and 4,400 ms. A 149-frame alternative was refused. | A generated Matroska file. No DVD menu, angle, mixed-field material, real dialogue or neural treatment. Energy is measured in 40 ms bins. |
| New [Projects restore regression](../tests/test_snapshot_cli.py) | Created and verified a ZIP, made the source workspace unavailable, refused a wrong digest and a reused destination, and reopened the recovered project. Both asset hashes, 288,000 samples, 150 frames, cuts and cue boundaries matched. | Same host, small unsigned project. No recovery-time commitment, approved production master, off-site failure or external provider recovery. |
| [Deployment checks](../tests/check_deployments.py) | Three Compose configurations and the Kubernetes manifests including the inbox variant passed configuration and schema checks against 1.34. | No live image build, readiness, volume, node loss, ingress, GPU or rollback evidence for this release. |

## Release sequence from the original assessment

### 1. Make one installation reproducible and recoverable

**Release engineering.** Preserve the offline local-image option. Add a production profile that accepts registry images by digest. Both [Projects](../k8s/projects.yaml) and [Review](../k8s/studio.yaml) currently reference local `latest` images with pull policy `Never`. The [release tool](../tools/release.py) checks the image identity but requires that local tagging convention. The Review media claim must be provisioned separately.

- Build each image from a clean, identified commit with pinned base, dependency hashes and recorded FFmpeg build features. Keep a bill of materials, licenses, provenance and signed image digest together. Run the release suite in CI using generated fixtures only. Reject missing, skipped, dirty or mismatched evidence. Keep promotion a separate approval.
- On a fresh Docker host, import the timing chart, render, review, save notes, verify the ZIP, stop and recreate both services, and confirm persistent state. Test ownership with the configured non-root user. Confirm that the chosen image supports every advertised codec and DVD feature.
- On a disposable cluster, prove claim provisioning and reattachment, read-only media, network policy, transport and browser recording over the intended origin. Interrupt a job, replace its pod, drain a node, reattach storage and roll back to the previous image and compatible data. Preserve the previous backup until the rollback rehearsal passes. Require exactly one writer, no duplicate publication and matching approved file hashes.
- Keep CPU and GPU claims independent. The Projects image supports manual processing. Test local inference in its own pinned runtime before advertising a GPU deployment.

Use [Kubernetes image identity](https://kubernetes.io/docs/concepts/containers/images/), [persistent volume modes](https://kubernetes.io/docs/concepts/storage/persistent-volumes/) and [SLSA build provenance](https://slsa.dev/spec/v1.2/build-requirements) as design references. No conformance level is claimed.

**Operations.** Define the maximum acceptable loss of edits and time to recover with the studio. Measure both on a host with no access to the originals used in the rehearsal. Include approved and unapproved episodes, external inbox references, pending jobs, changed decisions and existing audio.

| Custodian | Material to recover | Acceptance evidence |
| --- | --- | --- |
| Projects operator | [Workspace snapshot](../tools/workspace_snapshot.py), referenced assets, editions, attached review ledgers and separately held digest | Restore into a new location. Independently decode a signed master, compare every approved hash and demonstrate that changing a cue or mix invalidates its dependent approval. |
| Review operator | Catalog, read-only media and inspection plates, separate Review ledger and client exports | On another workstation restore the matching edition, notes and audio. Compare original take bytes, cue binding, offset and gain. Check a mismatched edition remains held. |
| Platform operator | Runtime registrations, model versions and permissions, application settings, identity mappings and key recovery | Reprovision without pointing at the former workstation. Demonstrate a conventional job with no models and a controlled stop when an approved provider is unavailable. |
| Archive custodian | Immutable source material, rights records and independently retained masters | Reconcile inventory and digests, run periodic restore sampling, record exceptions and prevent pruning while material is under retention or review. |

A delivery ZIP is a distribution package. The workspace snapshot covers a different set of files. Neither replaces custody of the original sources or independent Review browser exports.

### 2. Make collaboration attributable before sharing the desk

**Identity and approvals.** [Projects](../desk/store.py) records the entered reviewer name, digest and attestations. [Review](../web/review.js) uses a local display label. Preserve the existing revision checks and bind decisions to authenticated users. Add self-hosted single sign-on, project membership, separate editor, performer, reviewer, release and administrator permissions, and a distinct final approver for shared production.

- Exercise a role matrix with two projects. Inspectors can review only their assigned material, performers see assigned lines, and an editor cannot approve their own release under the two-person policy. Removing a member must end access. Verify API decisions as well as visible controls.
- Capture actor, time, project, revision, reason, prior state and approved digests in an independently retained audit record. Verify the history can reconstruct a released master and its revocation after a correction. Keep private text, tokens and recordings out of operational logs.
- Make each approved release link the exact source clock, shot set, subtitle revision, voice permission, mix and delivery. Revisions must invalidate stale signatures. Previously downloaded files need a downstream recall procedure.

**Recording continuity.** [Review takes](../web/audio-tools.js) are stored in browser IndexedDB. Add durable server custody with resumable transfers, original hashes, independent backups and an explicit local, transferring or verified state. Retain local originals through server verification. Link Review notes and Projects revisions without requiring manual file matching. Demonstrate recording, network loss, browser restart, resume, another workstation and conflict resolution without duplicate takes or misplaced cues.

**Work scheduling.** [The Projects runner](../desk/runner.py) serializes work against a [single SQLite writer](../desk/store.py). Keep one writer per workspace while measuring the actual queue. Do not scale by increasing the deployment replica count. For distributed processing, separate scheduling and execution. Bind jobs to immutable inputs, worker capabilities, expiring claims and one accepted result per revision. Measure queue wait, cancellation time and storage pressure before choosing a database migration.

**Operations visibility.** Connect health and readiness to structured events, metrics, traces and alerts. Track queue age, throughput, stalled jobs, failure reasons, bytes remaining, GPU peak memory, stale approvals, backup age and recovery outcomes. Exercise a failed worker, storage exhaustion and a missing model. Each alert needs an owner, a runbook and tested recovery instructions.

### 3. Qualify each media workflow on approved material

Build a private evaluation set with a source digest, expected clock and named reviewer for each case. Keep private clips, voice files, scripts, telemetry and individual approvals outside the repository. Require evidence for each supported source and delivery profile. Set quality thresholds before viewing the candidates.

| Workstream | Improvement and required test | Release decision |
| --- | --- | --- |
| DVD and file intake | Add resumable intake for large sources. Test actual authorized, unencrypted multi-title discs, wrong angle, duplicate episode, discontinuous timestamps, alternate language tracks, variable rates and interrupted copies. The current [disc test](../tests/test_disc_intake.py) exercises the catalog with simulated assets. | Every title reconciles to one expected edition, with digest, audio selection and cadence checked. Reject ambiguous mappings and incomplete copies. |
| Preservation and picture | Review one full episode plus hard scenes with tiny faces, fine lettering, pans, holds, transitions and mixed fields. Compare source, conventional resize and neural output at display resolution and native crops in motion. Flag changed facial features and inspect both sides of every cut. Track accepted and rejected shots. | The approved cadence map accounts for each frame. Zero unresolved critical losses. [Master verification](../desk/master.py) checks the package against the approved render. It cannot determine whether the render changed the drawing. Keep creative redraws separate. |
| Color and delivery | [Picture processing](../desk/picture.py) currently targets SDR with 4:2:0 output and holds recognized HDR sources. Verify ambiguous matrix and range decisions with known bars. Test signed MKV delivery, SRT and ASS on two independent players. Add higher bit depth, HDR, broadcast packages or surround sound only for a defined delivery contract. | Preserve separate archival sources. Document supported formats. Prove black and white levels, aspect, stream order, seeking, last frame, sidecar rounding and audio length per target. |
| Subtitles | Have a bilingual editor independently annotate a reference scene. Compare names, register, omissions, speaker identity, timing outliers, overlaps, reading speed and signs. Review the entire episode at speed, then run both exports through a different renderer. | Report timing error against the agreed reference, including the worst cases. No unintended omissions, unresolved mistranslations, unapproved lines or collisions. Never certify language from a clock test. |
| Recording and dubbing | Test real audio interfaces, device changes, retakes, lost connections, clock drift, pickups and music and effects alignment. Measure loopback latency before recording. Compare human takes and authorized stock drafts for pronunciation, character continuity, acting and sync. Review cross-episode consistency and permission withdrawal. | Retain original takes. A director selects performances, an engineer checks every edit and loudness against the intended specification, and permissions cover the exact version. A synthetic sync pass provides no acting-quality evidence. |
| Local inference | Test each registered model on the intended GPU with network access disabled, including missing weights, low memory, cancellation, unload and restart. Record model and runtime digests, peak GPU and host memory, processing time per finished minute and reviewed quality against a conventional baseline. | Require repeatable completion within the approved resource budget, no silent substitution and preservation of manual work when generation stops. The public spatial adapters do not provide the separate generative redraw pipeline. |
| Usability | Observe an editor, translator, actor and approver working without developer help. Test keyboard-only use, screen readers, focus recovery, zoom and device changes. Include Manual with no models, assisted with a declined draft and Automated with a required human hold. | Users can identify the current edition, next action, storage location and recovery path. Record task success, elapsed time, mistakes and interventions. Assess against [WCAG 2.2 AA](https://www.w3.org/TR/WCAG22/) before claiming accessibility. |

### 4. Prove sustained operation

Start with one real episode and repeat a representative section in each operating mode. Then run multiple full episodes concurrently across independent workspaces within the approved resource budget. Exercise long queues, renderer restarts, storage pressure, device contention and a deliberately unavailable provider. Recheck outputs after restart and compare with the approved run. Schedule a sustained test at the proposed studio workload before committing to capacity or availability.

Record the commit and built image digest, site profile, input and output digests, approved reference, expected and observed results, operator, independent reviewer, elapsed time, incident and rollback decision. Keep blocked, failed, passed and untested results distinct. Repeat affected checks after code, model, driver, storage or delivery-profile changes.

## Reproduce the technical checks

Use the [contributor setup](../CONTRIBUTING.md), a clean Git checkout, normal Python with assertions enabled and a fresh external output directory for each command.

```sh
python -B tests/check_checkout.py --out ../candidate-projects --require-clean --browser chrome --profiles
python -B tests/acceptance.py --output ../candidate-review --browsers chrome
```

Use the additional Edge option on supported systems. The checkout runner records the commit and selected groups. The clean option refuses unknown or dirty Git state and checks the source again after execution. Confirm the expected groups actually ran, inspect the test count and skips, and preserve the separate Review results. An unchanged Git state does not attest to model files, installed tools or running images.

For a larger, separately budgeted recovery drill, run `python -B tests/routing_cases.py --out ../candidate-routing`. It keeps multiple copies of the synthetic workspace. Review the [test](../tests/routing_cases.py) before sizing storage. This exercises approval invalidation and cold restoration across multiple episodes. It has no standing as a production disaster-recovery exercise.

**Progression rule** — A technical pass qualifies a build for supervised evaluation. A shared pilot requires authenticated access, tested storage recovery, durable recording custody, a working rollback and a named operator. Production adds signed editorial evidence, measured capacity, tested incident response and acceptance by the studio responsible for the material.
