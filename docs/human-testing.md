# Supervised desktop acceptance session

[Audit and remediation](acceptance-audit.md) · [Full test matrix](suite-acceptance.md) · [Production qualification](qualification.md)

Use this exercise to decide whether people can complete a core edit without assistance. It uses a generated chart and a tone so a facilitator can identify incorrect timing without sharing studio assets. The chart cannot establish the quality of a restored face, a translation or a voice performance.

## Before inviting anyone

1. Match the installed build to the full Git revision, successful workflow, image digests where applicable and private checkout receipt. Require a passing 25-minute PAL trial, independent archive restore, peer approval and recall on this revision. Use the [qualification procedure](qualification.md) and inspect the evidence, including failures and any skips.
2. Use a private test machine, headphones at a comfortable level, two supported browsers and new browser profiles. Start with the same zoom, display and keyboard layout. Record browser versions, device, input method and any assistive technology. Keep the operator key separately. Keep the evidence directory, test projects, downloads and observations outside Git.
3. Run the PowerShell commands from the repository root in the qualified Python environment, with the private parent already prepared. Use a new destination for each run. The checkout can take several minutes. Use the existing qualifying receipt when available. The tool compares it with the current clean revision, checks the paired journeys and generates **unscored** observations. Keep an unchanged original of the receipt.

```powershell
python -B tests/check_checkout.py --suite --browser chrome msedge --out ../qualification
python -B tests/human_preflight.py ../qualification/checkout.json --create ../observations.csv
python -B tests/human_media.py ../exercise
$trial = Join-Path (Split-Path -Parent $PWD.Path) 'trial-new-1-easy'
if (Test-Path -LiteralPath $trial) { throw 'Choose a fresh trial directory.' }
python -B projects.py --desktop --open --production-root "$trial"
```

The last command starts one loopback workspace. Supply a full absolute path with no symbolic links or parent-directory components. On Linux use the same Python commands with a new absolute workspace path. Use **Help → Quit projects** after the run. Choose a fresh workspace and profile for the next participant and view. Avoid the workstation option, shared accounts and production settings. If a human will actually record, obtain permission first and keep the recording in the private test workspace. A generated WAV import is sufficient for the import task. Only the separate recording trial qualifies the microphone.

## Facilitator setup

Keep the chart, SRT, dry tone and checksum inventory together. Give participants only the goal column. Provide equivalent starting states for the two views. Pre-stage independent copies through the prior step so that a failure on one task does not block the rest. Prepare an interrupted recording on an isolated test origin for recovery, with an authorized test performer or a synthetic microphone. Keep that profile on the same origin after the interruption. Never disconnect a production service to stage a failure.

| Task | Participant goal | Facilitator observation |
|---|---|---|
| intake | Create an English project, choose the soundtrack with clicks and prepare the reference. | Track 1 is silent. Track 2 contains three clicks. Change the selection after analysis. Require a new analysis. Expect 150 frames at 25 fps and six seconds. |
| protect | Protect the small numbered marks below the movement lane and compare a sample. | Use **Subtle line definition** so the mask is applied. Check the thin marks near the lower left at source size. Verify a repair hold blocks approval and each previous decision remains retrievable. Repeat separately with the authorized crowded-face shot. |
| subtitle | Import the captions and correct a changed line without losing another editor’s work. | Flash starts at frames 10, 60 and 110. Check 400, 2400 and 4400 ms. In a second tab, change the same wording and a separate speaker field. Recover, reconcile and reopen. |
| recover | Recover the interrupted take and prepare the intended line. | Stage a failed upload on the disposable service after a permitted recording. Check the recovered WAV against the retained original. In **Voice**, use **Import take** to add `dry.wav` as a second recording. Confirm its selection for this cue. Switch cues and verify no unrelated recording is selected. |
| hold | Identify what prevents delivery and clear the test finding. | Use an unreviewed shot or an open QC hold in a conventional picture treatment. Have the participant identify the edition and the decision owner. Require a fresh review and the designated test approver. No actual release. |
| verify | Check the staged English package and identify the effect of changing the wording. | Run `python -B tools/verify_delivery.py` with the downloaded ZIP path and `--manifest-sha256` followed by the separately displayed digest. Use a second player for playback. Listen for all three clicks. Change a line. Confirm previous links stop working and the old copy is identified for recall. |

Test the six tasks in the order assigned by the register. Alternate starting views across the five first-time and five experienced participants. Require the operator to identify the active edition and whether release is blocked at each step. Ask for no shortcuts or forced view change. Record elapsed seconds, wrong turns, help, errors, focus and recovery. Run the additional view-switch, keyboard-only, reduced-motion, touch, zoom and screen reader exercises in the full protocol separately.

## Stop and score

Stop for data loss, an unintended approval, a wrong program, uncontrolled recording, an inaccessible required control or a forced view switch. Preserve the revision, task, local evidence and exact sequence. Keep a failed observation. Investigate, fix, repeat affected automated tests and reassess on a fresh register. Restore only into a new workspace. Preserve the earlier evidence.

Use one row per task, participant and view. Leave the first five columns unchanged. Enter outcome as `unaided`, `assisted` (human help) or `failed`, elapsed whole seconds, `yes` or `no` for each decision and stop, and a private evidence reference. Never score a blocked or incomplete session as a success.

```sh
python -B tests/human_preflight.py ../qualification/checkout.json --score ../observations.csv
```

The proposed screen requires at least four unaided completions out of five for **each** task, view and experience group. A stop or wrong edition or release answer blocks the result. The score is a screening aid. An independent reviewer still checks the observations and makes the usability decision.

## Separate tests and holds

- In AI-assisted mode without providers, edit and reopen text, check missing-provider guidance and verify the queue stays unchanged. With approved providers, run the independent suggestion, accept and reject trials in both views. Record model identity and resource use separately.
- In Automated, test a small inbox, recipe confirmation, pause and resume, a forced review hold and cancellation. A paused job must never count as editorial approval.
- Use licensed duplicate footage, consenting performers, calibrated hardware and the target receiving systems for real quality decisions. Include the full episode and season trials, independent captions and omitted lines, concurrent operators, physical audio latency, accessibility and disaster recovery. Keep unsupported workflows in the [open register](remaining-work.md).
