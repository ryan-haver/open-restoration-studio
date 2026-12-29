# Professional suite acceptance and validation

[Facilitator guide and scorecard](human-testing.md) · [Delivery plan and feature tests](professional-suite.md) · [Current qualification](qualification.md) · [Contributor setup](../CONTRIBUTING.md)

The release checks now run Practice and Projects in isolated Easy and Advanced workspaces. They compare completed journeys, screen coverage and deterministic media observations. Review checks both directions of a view change while looping. The full matrix below remains the acceptance target. The existing release checks remain required. Use one register per candidate revision. Split multi-part requirements into separately testable actions, for example D2 export, import and independent readback for each supported format. Passing a single example does not close an entire area.

## Test every user action in both views

Use the same fixtures, actor permissions, provider availability and starting revision for both runs. Restore a fresh copy between runs. Exercise Projects and Review wherever the action appears. Include setup, previews, cancellation, repair, export, administration and recovery.

| View | Manual | AI-assisted | Automated |
|---|---|---|---|
| Easy | Guided manual steps with models absent | Explain a local suggestion, compare, edit, reject and accept | Explain the recipe, preview batch scope, pause and resolve an exception |
| Advanced | Direct manual controls with models absent | Inspect settings and provenance, compare, edit, reject and accept | Inspect recipe inputs, queue, retry and resume from the same exception |

For each action run all applicable cells plus Easy → Advanced → Easy and the reverse. For operations that do not use AI, verify identical behavior under each processing policy. For model-specific actions in Manual, verify zero inference, a clear explanation and a usable manual alternative. For a missing provider in the other policies, offer setup, fallback or a safe pause. A disabled action cannot count as a successful model run.

1. **Discover.** Start at Projects or the corresponding Review panel with no saved preferences. Find the operation by its visible label. No shortcut, CLI, view change or prior knowledge of a file path may be the only route. Show the reason and next action when unavailable.
2. **Compare.** Choose identical settings through each view. Compare normalized requests, saved values, affected items, clock, approval losses, decision records and file inventory. Ignore only documented volatile values such as request IDs and timestamps. Match deterministic hashes where applicable. For variable encoders and inference, compare decoded media, settings, approved tolerances and human dispositions.
3. **Switch.** Change view before save, during a slow operation and after an error. Check draft values, focus, selection, playhead, loop, current take, upload progress and job identity. Switching alone must never submit a mutation, reload media, stop a take, reset a custom parameter, create a job or change the revision. Test blocked browser storage and two independent tabs.
4. **Interrupt.** Cancel before apply, lose a response after the server accepts it, retry, close and reopen. Verify exactly one accepted action, no silent loss and recovery of the previous good version. Restore an earlier edit after revoking a permission. The revocation must remain effective.
5. **Verify externally.** Download or restore a result using a second tool or clean installation. Check every advertised stream and sidecar. Exercise incorrect input, rejected values, expired authority and insufficient space. Ensure actionable errors preserve the original.

## First browser test

[Review recovery](../tests/recovery.cjs) runs navigation separately in both views. Keep the following checks as regression requirements.

- Open the same subtitle fixture at frame 27. Choose Previous and verify frame 26. Start and stop the cue loop without changing views. Go Home and choose Next. Expect frame 26.
- Select a filter that hides intervening cues. Verify both directions skip hidden lines and the boundary message keeps the playhead still. Disable character shortcuts and repeat with labeled controls and keyboard focus.
- Repeat during a loop with a view change. Stop in the other view. Verify the cut, filter and draft are unchanged and the loop stops exactly once. Confirm navigation cannot interrupt recording or saving.
- Add an independent assertion for the compact layout. Every required action must remain visible or reachable by a labeled disclosure. A visible group with hidden children fails.

Extend [Practice](../tests/practice-client.cjs), [Projects](../tests/check-projects.cjs), [dialogue](../tests/dialogue-client.cjs) and [workflow](../tests/flow-client.cjs) journeys using the same parameters. Require test output to name the action, view, policy and result. Update [the checkout gate](../tests/check_checkout.py) and its [regression tests](../tests/test_checkout_gate.py) to reject omitted, duplicated or skipped required cases.

## Ease of use and accessibility

Proposed release targets for this project follow. Set and record final targets before scoring a candidate.

- Test 320, 390, 768, 1024 and 1440 pixel widths, 200% and 400% zoom, keyboard-only, touch, reduced motion, high contrast and a screen reader on each supported desktop platform. Confine essential horizontal scrolling to the timeline or image. Keep primary actions, errors and recovery reachable.
- Run automated accessibility checks after opening dialogs and after errors. Require zero unresolved serious or critical findings, no keyboard traps, meaningful names, visible focus, non-color status cues and announced progress without continuous playback chatter. Confirm with a human tester.
- Recruit at least five first-time editors and five experienced operators. Use equivalent fixtures and alternate which view comes first. Ask each person to ingest, protect a small face, correct a cue, recover a take, resolve a hold and verify an export. Record completion, wrong turns, requests for help, time, mode switches and unrecoverable errors per task and view.
- Require at least four of five people in **each** group to finish **each** task unaided in each view. Require all to identify the current edition and whether release is blocked. Any unintended publication, destructive edit, consent bypass, inaccessible required action or forced switch blocks acceptance. Fix and repeat the failed task with fresh participants. Treat this as a usability screen, not a population estimate.

## Release trials

Run these on the same candidate, in sequence where one depends on the previous result. Use generated signals and non-sensitive fixtures in public CI. Keep real recordings, source masters, identities, private glossaries and site evidence under controlled local custody.

| Trial | Required evidence and acceptance |
|---|---|
| Change review | Each implementation includes unit and integration checks, both-view browser cases, error recovery, operator instructions and rollback. A reviewer independent of the author checks the exact revision, reproduces failures and confirms fixes. |
| Clean build | Run the [documented suite](qualification.md), extended picture, dialogue, routing, [interchange](../tests/interchange.py), team recovery and long-program tests. Repeat on supported Windows browsers and the Linux container. Require all applicable groups, no skipped mandatory tests, and the matching image and attestation evidence. |
| Media reference | Use a 720 × 576 PAL 4∶3 sample at 25 fps, progressive and interlaced material, telecine, fractional rates, shifted starts and synthetic speech markers. Include damaged and clean controls. Require exact frame order, agreed sample count, no cumulative drift, all 150 expected markers in the 25-minute test and zero cue timing error in that fixture. Its 40 ms bins cannot certify real lip sync. |
| Detector calibration | Set per-defect limits with the picture, language and audio leads before testing. Separate tuning material from the holdout set. Report precision, recall, missed critical defects, false alerts per hour and time to resolve by category. Include legitimate pauses, repeated drawings, fades and intentional silence. Any missed seeded release blocker fails. |
| Real editorial pass | On an authorized duplicate, inspect every shot at native size and in motion. Compare the crowded-face failure case, dialogue, hands, text, cuts and scene transitions. Bilingual reviewers check all speech, names and timing. Independently verify the signed deliverable on two playback systems. Collect time-coded decisions, including rejected proposals. |
| Hardware and performance | Record exact device, driver, model and recipe versions. Run a full authorized episode and a sustained batch on the target GPU. Measure peak VRAM, system memory, temporary disk, queue latency, throughput, cancellation and model unload. Require no out-of-memory failures or unplanned offload. Measure real booth loopback and listen to every splice against the agreed sync limit. |
| Season and team | Process a complete representative season with media, alongside the 78-record metadata drill. Use concurrent editors, reviewer, mixer and independent approver across two projects. Exercise conflicting saves, reassignment, provider outage, mid-season restart and recall. Reconcile job, cue, take and final file inventories. A metadata-only restore cannot close this trial. |
| Site recovery | Agree permitted downtime and data loss before the drill. Rehearse a clean desktop install, Docker, then isolated Kubernetes with persistent volumes. Simulate storage pressure, worker loss, expired leases, node loss, a failed upgrade and rollback. Restore off-host, measure both objectives and compare originals, takes, decisions and outputs. Require alerts to reach a human and no double publication. |
| External acceptance | Obtain recipient specifications before building presets. Independently import each advertised NLE, DAW, subtitle and broadcast profile. For IMF, verify the original plus supplement and have the recipient play the corrected composition. Record application versions, exceptions and written dispositions. |

## Evidence and decision

For every action record its product ID, build and image digest, fixture identity, configuration, required roles, test names, Easy result, Advanced result, processing-policy results, switch and recovery results, measured values, evidence links, defects, owner, reviewer and date. The release owner records one of **planned**, **implemented**, **automated checks passed**, **independently verified**, **accepted** or **blocked**. A blocked row names the missing dependency and next check. Start every new row at planned.

Publish a summary with separate lists for engineering still open, validation still open and completed evidence. Require the restoration artist, bilingual editor, director, mixer, accessibility tester, operations owner and independent approver to sign their areas. Retest impacted workflows whenever a source edition, model, consent, toolchain, deployment profile or output specification changes. Preserve the last accepted release and matching backup until rollback has been exercised.
