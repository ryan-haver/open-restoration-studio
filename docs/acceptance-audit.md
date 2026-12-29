# Human acceptance preparation

Baseline [5e83da0](https://github.com/ryan-haver/open-restoration-studio/commit/5e83da0cde3ec8b418e6d386fd0fe54aadeec763) · [Full feature plan](remaining-work.md) · [Acceptance protocol](suite-acceptance.md)

The goal is a repeatable, supervised human test on a pinned build. Make a separate decision for each capability. An unavailable feature cannot earn a pass via a manual fallback. Keep the full product and production gates open until their own evidence exists.

## Findings and remediation order

| ID | Reproduction or evidence gap | Repair and exit test |
|---|---|---|
| H1 | Lose the response to Add episode and submit the same dialog again. Two episodes can be created. | Give the form one submission ID. Commit it atomically with the episode. Repeat after restart, reject changed data, allow a deliberate new episode with the same name. |
| H2 | Analyze, change track or DVD program, then build the old reference. Change a saved picture setting, then sign or render the old sample. | Compare live choices with the prepared version. Refuse downstream actions until reanalysis or a saved fresh sample. Verify no job, revision or form loss on refusal and verify recovery. |
| H3 | Edit a cue during its delayed save. The later text can be mistaken for the submitted draft. Merge a custom dub with default English and one line may be lost. | Prevent input races without dropping recoverable text after failure. Require an explicit wording decision for mixed overrides. Exercise slow replies and interrupted saves, split and rejoin. |
| H4 | Export a selected recording crossing a program edge. The offline mix can silently shorten speech. | Check the audible range at both edges before export. Identify the cue, allow silent padding, prove an adjusted take exports. |
| H5 | Anamorphic PAL Archive reports display width as stored width. Halfway cases round differently. Adding a separate shape changes the feather on an unrelated box. | Match the renderer clock and size calculations. Use one protective rasterizer. Test fractional rounding and disjoint masks. |
| H6 | A brief flash or hold at a 1,200-frame processing boundary can evade detection. | Recheck adjacent frames on the joined output within each shot. Preserve absolute frame numbers including cached segments. Exercise both sides, intentional cuts and stable controls. |
| H7 | The previous browser matrix recorded manual and automated controls without exercising AI-assisted fallback. Screen labels alone cannot establish the selected policy. | Verify the real episode state, missing-tool guidance, manual continuation and mode switches in both views. Record distinct evidence from a live provider trial. |
| H8 | A passing checkout cannot show that all human trials have suitable inputs, staff or devices. | Add a facilitator checklist and repeatable evidence checks for one revision. Verify incomplete and conflicting results fail. Include isolated workspace, tasks, stops, resets and a record for each participant. |
| H9 | Unchanged cue saves invalidate approved work. Accessible WebVTT written at 80% fails reimport. Selection summary uses a different numbering base than its checkboxes. | Preserve downstream versions on normalized no-ops. Read both lower placements and emit one. Show one-based selection labels. |
| H10 | A take with a long count-in can receive an offset that its own archive reader refuses. | Use consistent take and program timing checks for settings, export and restore. Verify long count-ins and genuinely out-of-range data. |

## Additional findings from the specialist reviews

- H11. While microphone access is pending, Cancel must release the UI immediately and close any late stream. Opening and active recording need distinct states. Test delayed permission before the generated recording.
- H12. A take from another cue can be offered by default. Bind newly uploaded choices to their source cue and require explicit selection otherwise. Verify corrected imports supersede earlier choices.
- H13. An odd preview width fails H.264 encoding. Round the preview to even dimensions. Reuse the non-secure-context compatible form identifier for templates. Restore blank cue times as incomplete and prevent accidental zero-time edits.

- H14. Audio note jumps need to verify the heard mix and level, even across cuts. Stop the audition on a mismatch. Cancel stale preview listeners before a punch. Interrupted picture playback must end a punch safely and stop comparison audio.

## Method

1. Inspect tracked production, browser, tests, packaging, setup and operating documents. Trace intake through stored state, worker, preview, approval, package and recovery. Reviewers independently examine picture, editorial and sound workflows. Record additional reproducible issues before fixing them.
2. Fix H1–H6 with focused regressions. Preserve immutable inputs, prior decisions and the last working version. Commit by concern. Have independent reviewers recheck changes. Address corrections before qualifying the candidate.
3. Complete H7–H8. Run syntax and lint checks, units, paired desktop browsers, generated media, interchange, team restore, long-program timing and GitHub image and deployment checks. Check exact commit identity, skipped cases, report consistency and outstanding failures. Keep private reports outside Git.
4. Hand off only the supported test lanes. Block live AI without approved providers, studio tests without equipment and real content review without authorized duplicates. Never infer human results from automated checks. Reopen failed lanes on any affected change. Revert via the previous checkout and an isolated matching backup, preserving failed evidence.

For a production decision use the full 26-area register. Cross-project administration, distributed workers, bitmap recognition, structural redraw, live multitrack recording and recipient-specific mastering still require separate engineering and qualification.
