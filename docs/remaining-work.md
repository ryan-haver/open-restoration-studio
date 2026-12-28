# Professional suite completion and acceptance

[Feature contract](professional-suite.md) · [Test protocol](suite-acceptance.md) · [Operator guide](professional-tools.md)

Starting point [df46c1c](https://github.com/ryan-haver/open-restoration-studio/commit/df46c1c9b8c7b8431dbe329fff876bdcd006bb85). The aim is a first-time editor and a studio operator both finishing intake, repair, localization, recording, review and delivery. Each must be able to work in either view, without requiring a model for manual operations.

Use the work list below together with every control and example in the feature contract. Each row describes outstanding work, its dependencies and the evidence required to finish. A partial implementation stays open. Rows with different owners can proceed independently against fixtures. Integration follows the dependencies. Never count a test environment or a missing provider as a successful production run.

## How to execute a row

1. Start a branch from the recorded baseline, or continue the existing candidate branch. Identify the responsible discipline, affected source modules, current behavior and smallest failing fixture. Keep existing tests. Store private fixtures, names, logs, models and signed reviews outside the public tree.
2. Implement the operation once in the service or shared editor. Give Easy a clear next step, consequences and an expandable adjustment panel. Give Advanced the same operation with detailed fields. Preserve active state during switches. Keep the original immutable and the previous revision recoverable. Preview affected frames, costs and lost approvals. Commit only on explicit confirmation against current inputs.
3. Test identical input in both views with Manual, AI-assisted and Automated. Include both switch directions, keyboard, touch, zoom, offline or unavailable tools, interruption, cancel, retry, undo, stale revisions and independent readback. Record applicable exceptions and manual alternatives. Verify zero inference for Manual. No approval by an automated job.
4. Commit the implementation and regressions. Reviewers reproduce the result and recheck fixes on the exact build. Record test, fixture identity, operating policy, measured output, expected tolerance, role and evidence for each action. Avoid collecting private material in diagnostics. Reopen affected tests on any input, model, permission, configuration or revision change.
5. For each dependency, integrate only after its invariants are verified. Roll back by stopping new work, preserving incomplete evidence and restoring the matching software, database and files in an isolated workspace. Reconcile completed publications before resuming. Keep the previous release available through acceptance.

## 0 · Interaction and verification

UX and QA own the command inventory. Derive actions from Projects, Review, setup, administrative and recovery screens. Trace every enabled action to a result or side effect and compare it across views. Check focus, screen reader names, dirty values, selection, playback, pending files, running jobs and permissions when switching. Include negative tests for unavailable actions and compare rendered media or state, not just screen counts. Cross-check the inventory after every UI change.

## 1 · Recoverable editorial work

Media engineering owns the master clock and editorial history. Use exact frame and sample indices for transforms. Preserve source timestamps and hash identity separately.

| ID | Implement in order | Close with |
|---|---|---|
| E1 | Extend checkpoint comparison to both directions, including added and missing items, changed boundaries, cast and take differences. Filter by track, time, operator and dependency. Restore selected compatible changes in one revision. | Reorder cues, split and join shots, withdraw permissions, race edits, undo after export and verify unaffected hashes. |
| E2 | Bind drafts to operator, project, prepared cut and base revision. Show original, saved and local fields. Merge disjoint edits only after review. Preserve competing versions through disconnect, reload and low disk. Extend to every writable form and recording. | Interrupt every save type. Use two tabs editing identical and disjoint fields and change cut while disconnected. Recovery must preserve both versions or explain why reuse is blocked. |
| E3 | After E1 introduce independently movable picture and effects against the reference. Preview linked slip, trim and ripple with locks, gaps and overlaps. Carry automation with clips. | Verify noncontiguous moves, offsets, holds, lead and exact undo at all supported clocks. Check decoded samples and image position. |
| E4 | Persist layouts and transport across display changes. Retain one audio source and restore focus on popup loss. | Unplug a real second display while playing, restore after restart and verify keyboard access and both zoom levels. |
| E5 | After E1–E2, inventory shared assets by content and permissions. Prepare the replacement separately. Import a validated old-to-new shot map, preview removals, repetitions and splits. Require explicit choices for ambiguities. Migrate only reviewed material, leaving the old edition playable. | Insert, remove and reorder shots. Prove captions on boundaries and cross-cut holds, reapproval, cancellation, stale map refusal and exact rollback. Repeat with a full archive on a second machine. |
| E6 | Exercise setup, tool discovery, storage checks, disc title and field-order selection with and without optional components. Give a manual recovery route. | Use clean desktop and container installations. Test insufficient space, missing codecs, wrong title and a real authorized source in two players. |

## 2 · Shared production

Platform engineering owns project boundaries, event delivery and exclusive publication. Retain the single-writer path throughout.

| ID | Implement in order | Close with |
|---|---|---|
| C1 | After E2 bind memberships and department roles to each project. Apply to jobs, files, search, suggestions and snapshots. Add marked overlays, offline responses and conflict review. | Exercise two projects and every role across reassignment, removal, offline replies, restore and independent approval. |
| C2 | After C1 expose versioned, minimal events with stable identifiers. Add opt-in destinations, durable retry, cursor replay, delivery history and calibrated estimates. | Interrupt the recipient, replay duplicates out of order, compare side effects and actual disk and duration against predictions. Verify operator receipts. |
| C3 | After E1 and C1 implement scheduling, durable ownership, fenced publication, bounded retries, device exclusion and backup verification. Enable distributed processing only after isolated recovery. | Lose a worker during render and publication. Prove one asset, no shared GPU collision, monitored failover, upgrade, rollback and off-host recovery within site targets. |

## 3 · Picture and defect measurement

Restoration and GPU engineering own picture quality. Label test shots before calibrating. Keep a separate holdout with distant faces, crowd pans, lettering, repeated textures, hands, frozen cels, transitions and edge cases. Reviewers inspect native-size crops in motion as well as stills.

| ID | Implement in order | Close with |
|---|---|---|
| R1 | Key individual vertices and interpolate compatible shapes. Reject invalid shapes and topology changes. Stop at occlusion, permit manual restart and record confidence. | Measure annotated mask coverage and protected details frame by frame, including occlusion, crossing, repeated patterns and cuts. |
| R2 | After R1 connect regional repair provenance and external repair validation to native comparison and revision history. | Compare identical inputs for zero residual. Change only the marked region and independently verify neighboring frames, audio and stale repair rejection. |
| R3 | After E3 and R2 add measured blend and cadence repair, temporal scratch localization, grain estimation and selective retention with bypass. | Compare injected defects with clean controls, including holds, hairlines, texture, dark frames, pans and grain statistics. |
| R4 | Establish reference range, matrix and transfer through the pipeline. Add curves, color wheels, clipping indicators and reversible shot matching. | Reopen graded bars, gradients and dark charts, measure round trips against declared tolerances and inspect on a calibrated monitor. |
| R5 | After R2 validate local provider profiles, guided keyframes, pose and depth sequences, overlap, interruption and model unload. After C3 test sustained batches. | Test 80, 81, 82 and multi-window shots, exact output timing, unchanged audio, memory, throughput and seam inspection on target hardware. Compare against conventional restoration. |
| Q1 | After R1–R4 calibrate localized warnings by defect class and route findings to reviewers. Repeat for R5. | Publish false alerts and misses on the held-out labels by class. Track the original region, corrections and unresolved blockers through rerender. |

## 4 · Language and access

Localization owns meaning and timing. Use an approved series glossary, record dialect, check each line against the performance and route unresolved differences to a bilingual editor.

| ID | Implement in order | Close with |
|---|---|---|
| L1 | After C1 rank only permitted, approved context and track terminology by character, register and edition. Flag conflicting spellings for explicit decisions. | Revoke an example during adoption and test ambiguous names, dialect and whole-series continuity with a bilingual reviewer. |
| L2 | After E5 add bitmap subtitle recognition with image references, confidence, forced-line distinctions and word alignment against local transcripts. | Verify disc timestamps, missing lines, repeats and gradual drift. Low-confidence suggestions require review and an editable manual route. |
| L3 | After L2 add language-specific tracks with independent approvals, overlapping dialogue, positioned sound events, style profiles and collision detection. | Round-trip overlapping cues, line breaks, markup, positioning and access captions. Verify on target players and with an accessibility reviewer. |

## 5 · Sound and performance

Director and mixer own monitoring and approval. Preserve original sound, dry recordings and evidence of scope for every generated voice.

| ID | Implement in order | Close with |
|---|---|---|
| A1 | After E3 and L3 calibrate loopback, then punch, pre-roll, post-roll, compare, comp and crossfade at exact sample indices. | Interrupt recordings, change devices, recover dry originals, inspect every splice and measure physical latency. |
| A2 | After C1 bind reusable profiles to explicit reference, voice, project, use and expiration. Add direction and auditions. Check permissions at enqueue, generation, adoption and release. | Withdraw while queued, rendering and delivered. Preserve evidence, block reuse and show recall and replacement paths. |
| A3 | After E3 inventory stems, isolate dialogue locally where permitted, measure leakage and edit supplied ambience and Foley. | Use known separate sources to measure residuals, phase and missing effects. Audition against the original and obtain approval. |
| A4 | After A1–A3 add automation, room matching, channel routing, surround, downmix and session exchange. | Verify labeled channels, impulse timing, loudness, true peak, polarity, mono compatibility and independent DAW playback. |
| Q2 | With L3 and A4 flag missing speech, timing drift, caption collisions, wrong speakers, leakage and lost effects. | Inject each fault, measure misses and false alarms, repair and recheck. Fail delivery on outstanding holds. |

## 6 · Mastering and recipients

Mastering owns each recipient specification. Qualify adapters separately on fixtures, then assemble the approved tracks from the same build.

| ID | Implement in order | Close with |
|---|---|---|
| D1 | After C3 add versioned house and recipient presets, batch conversion, channel and color mapping, sidecar inventory, validation and independent derivative approval. | Open every requested output on its intended system. Interrupt, retry, compare decoded clocks and revoke obsolete copies. |
| D2 | After E5, L3 and A4 qualify IMSC, SCC, STL, FCPXML and AAF in addition to existing exports. Report unsupported conversions and timing loss before committing. | Independently reimport each advertised format into its intended NLE, DAW or subtitle application with edit, metadata and drift comparisons. |
| D3 | After D1–D2 select the commissioned IMF profile, author composition and assets, validate, then publish a supplemental correction. | Independently analyze and play the original and corrected composition. Verify unchanged asset reuse and recipient acceptance. |

## 7 · Release decision

Run the [full release trials](suite-acceptance.md#release-trials) on one pinned candidate. Recruit five first-time editors and five experienced operators. Include real assistive technology, full authorized media, a sustained GPU season batch, physical booth, calibrated monitoring, two concurrent projects and a disaster recovery exercise on the intended infrastructure. Record target hardware, application versions, thresholds agreed before testing, measurements, failures, retests, remaining risks and named decisions. Keep studio assets and evidence private.

The release owner verifies every action and signs only after restoration, bilingual, direction, mix, accessibility, operations, recipient and independent review. Any incomplete implementation, untested dependency, unresolved blocker or missing decision keeps full release open. Limit use to supervised exercises until then.
