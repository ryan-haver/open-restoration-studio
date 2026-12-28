# Professional restoration suite delivery plan

[Remaining work, dependencies and release decisions](remaining-work.md)

**Planning baseline** [b9dc33b](https://github.com/ryan-haver/open-restoration-studio/commit/b9dc33b29e6a1adda46c1f2e4a5751cf7ee9edbf) · [Existing workflows](professional-tools.md) · [Feature requirements](product-plan.md) · [Acceptance tests](suite-acceptance.md)

**Release decision today** — supervised pilot. The [baseline run](https://github.com/ryan-haver/open-restoration-studio/actions/runs/52270050782) covers the existing product. The tables below define acceptance targets. See [implemented steps and open work](professional-tools.md#working-in-easy-and-advanced) for current scope. Running a software test does not sign off the corresponding milestone. Each numbered area carries forward the full requirements in the product plan. Retain working features and test them again as each gap closes.

The first deliverable is a short, recoverable restoration that a new editor can finish in Easy and an experienced editor can refine in Advanced. Both editors should be able to import a source, preserve a distant face, correct a subtitle, record a pickup and verify an export. Each should be able to finish in their original view.

## One workflow, two views

- **Easy** shows the active episode, the next decision, a preview and one primary action. Start from a named preset with a plain-language explanation. Keep every editable parameter available under a task-specific **Adjust** panel. Show custom values when present. Never quietly replace them with a preset.
- **Advanced** keeps the same steps, names and actions. Expose individual tracks, numeric controls, batch scope, diagnostics, keyboard commands and saved layouts inline. Include the guided previews, safe defaults and recovery actions here too.
- **Switching views** changes presentation only. Preserve the playhead, selected shots, cue filter, zoom, unsaved edits, pending uploads, recordings, queued jobs, approval state and focus. If a control moves into a collapsed panel, reveal it or move focus to its labeled trigger. Preserve the choice without depending on browser storage being available.
- **Processing is independent.** Manual never starts inference. AI-assisted presents local proposals with accept, edit and reject. Automated runs an approved recipe, pauses on uncertainty and never signs off for the user. Both views offer the same choices. When an operation intrinsically requires a model, explain the requirement and offer the manual route, such as importing a repair or recording a take.
- **Permissions are independent.** Same operator, role, project and installed tools must produce the same available actions and results. A reviewer cannot acquire editor privileges by changing view. Administrative controls belong under project settings for authorized operators in both views.
- **Every consequential action** shows affected episodes, time range, storage cost, pending approval losses and a before/after preview. Cancel preserves the last good version. Give a visible path to undo, recover or create a new revision. Keep original media immutable. No automatic release.

### How a difficult shot should work

A background character loses facial detail in a pan. In Easy, choose **Protect detail**, mark the face, play the preview and step through uncertain frames. If tracking stops, show the last trusted frame and choices to redraw the boundary, keep the source or split the shot. In Advanced, the same mark appears as an editable mask with vertices, feather, keys and confidence. Either editor can correct the mask, compare the same source frames at native size and approve a repair. A failed comparison opens a finding at the exact frame. An accepted repair invalidates affected approvals and leaves unrelated renders reusable.

## Build order

| Milestone | Start when | Deliver and demonstrate | Accountable leads |
|---|---|---|---|
| 0 · View parity | Baseline recorded | Inventory every command in Projects and Review. Close existing view gaps. Run the same task through both views, including a view switch during an edit. | UX and test engineering |
| 1 · Reliable editing | 0 passes | E1–E6. Complete an interrupted intake, restore a draft, edit linked tracks, reconform a new cut and reopen the project on another workstation. | Editorial and media engineering |
| 2 · Studio operations | 0 passes. Use the revision model from 1 before multiworker writes. | C1–C3. Demonstrate isolation, backup and restore, assignment, worker loss and a controlled upgrade. Keep the single-writer deployment available. | Platform and operations |
| 3 · Picture | 1 passes. Require resource controls from 2 for unattended batches. | R1–R5 and Q1. Qualify conventional preservation first, then compare optional local redraw against it. | Restoration lead and GPU engineering |
| 4 · Language | 1 passes. Can proceed alongside picture work on the locked reference. | L1–L3 and caption checks in Q2. Deliver independently reviewed multilingual and accessible tracks. | Localization and accessibility |
| 5 · Performance | 1 and the track model from 4 pass. Complete permission checks from 2 before shared voice use. | A1–A4 and sound checks in Q2. Cut a recorded scene, audition an authorized local proposal and recover after permission withdrawal. | Director and mixer |
| 6 · Delivery | Exercise adapters on fixtures early. Require 2–5 for final handoff. | D1–D3. Create a recipient-ready package, open it independently and deliver a corrected component. | Mastering and interoperability |
| 7 · Commissioning | Required workflows from 0–6 pass on the same candidate | Run the [release trials](suite-acceptance.md#release-trials) and obtain named acceptance. | Release owner and independent approver |

A partial milestone can ship as an explicitly limited pilot. Keep missing capabilities in the register. A full-suite claim requires all rows, both views and the release trials. An unavailable model, device, destination application or reviewer leaves its check open.

## Feature work by milestone

Each row is a work item. The last column is the minimum proof specific to that feature. Apply the [common test protocol](suite-acceptance.md) to every row. Easy users can open the controls listed under Advanced without leaving Easy.

### 1 · Reliable editing

| ID | Easy path | Advanced controls | Acceptance example |
|---|---|---|---|
| E1 | Compare revisions, restore one item and see what needs reapproval. | Filter changes by time, track, editor and dependency. Restore selected items from a branch. | Race two edits, undo after a render and recover a take. Reject stale changes, preserve withdrawal and prove unchanged segments retain their hashes. |
| E2 | Resume an interrupted upload or form from a recovery prompt. Compare conflicting copies. | Inspect transfer chunks, draft ownership, saved revisions and field differences. | Disconnect halfway, restart, submit the same chunk twice and change the source. Accept only a complete matching file once. Recover forms and recordings without mixing operators or cuts. |
| E3 | Link picture, dialogue, subtitles and effects, then move or trim a selection with sync warnings. | Track locks, slip and ripple edits, sample offsets, automation and configurable transport. | Move nonadjacent cues and takes at six rates with nonzero lead. Keep locked tracks fixed, preserve intentional holds and restore all offsets on undo. |
| E4 | Open a second viewer, recover a closed window and return to the active edit. | Save panel and monitor layouts with independent zoom and shared transport. | Block popups, unplug a display, resize, reload and reconnect. Keep one audio source, correct frame and caption, and accessible focus. |
| E5 | Reuse an authorized asset or match a replacement cut. Review a list of changes before applying. | Inspect asset identity, shared references, dependency graph and old-to-new frame map. Override ambiguous matches. | Insert, remove and reorder scenes, including repeated shots. Show unmapped items, never guess ambiguous matches, preserve unaffected approvals where valid and restore the original cut. |
| E6 | A setup check explains missing tools, codecs, models, storage and source choices. Offer Practice or manual work. | Inspect capabilities, versions, capacity estimates, disc titles, audio and field order. | On clean workstation and container installs, complete Practice without models. Refuse the wrong title, show a low-space recovery path and verify an authorized episode in a second player. |

### 2 · Studio operations

| ID | Easy path | Advanced controls | Acceptance example |
|---|---|---|---|
| C1 | Invite a teammate to a project, assign a marked frame, mention a reviewer and resolve conflicting edits. | Project roles, department queues, freehand overlays, notification routing, field-level comparison and approval history. | Test two projects, concurrent editors, role removal, offline replies and a rejected repair. No cross-project access, lost updates or self-approval where separation is required. |
| C2 | Show time and disk estimates with assumptions, a task inbox and a test notification. | Versioned API and event schemas, opt-in webhook destinations, replay, retry history, estimate error and storage headroom. | Compare forecasts to real batches. Simulate outage, duplicate and reordered events. Replay from a saved cursor without duplicate effects. Keep private text and paths out of integration payloads by default. |
| C3 | Choose local or managed workers, schedule verified backups and follow restore or rollback steps. | Worker leases, GPU and storage budgets, queue priorities, monitoring, alert routes, retention, failover and upgrade controls. | Lose a worker during render and publication. Prove one committed result, no conflicting GPU reservation and recovery from an independent copy within agreed limits. Exercise alerts and roll back a schema upgrade. |

Keep desktop and single-host Docker usable without a cluster. Introduce distributed execution only after proving exclusive ownership, bounded retries and a single authoritative publication path. Preserve the old deployment and a verified pre-upgrade snapshot until independent recovery passes.

### 3 · Restoration and picture quality

| ID | Easy path | Advanced controls | Acceptance example |
|---|---|---|---|
| R1 | Draw a shape around a detail and follow it until confidence drops. Correct or stop. | Polygon vertices, deformation, scale, occlusion, feather, key interpolation and per-frame confidence. | Test small faces, hands, hair, lettering and weapons crossing during a pan. Compare to annotated masks. No silent drift through an occlusion, repeated pattern or cut. |
| R2 | Compare repairs and choose original detail, gentler processing, retry or external correction with a reason. | Linked native-pixel views, overlay, difference, regional blend and repair provenance. | Equal images show zero residual. Locate injected loss, reject mismatched clocks and stale corrections, and verify the protected crop and unchanged neighbors after export. |
| R3 | Select dust, scratch, flicker, compression, blend or grain repair and compare a short preview. | Scratch masks, temporal radius, cadence diagnosis, grain analysis, retention and reapplication, filter order and bypass. | Inject known defects into clean charts and moving line art. Measure residuals against the clean originals and separately inspect hairlines, held cels, fades and intended grain. |
| R4 | Match a reference still, adjust exposure and color, then inspect clipping warnings. | Curves, wheels, shot matching, range, transfer, matrix, scopes and reference display settings. | Decode ramps, bars, dark gradients and skin-tone fixtures through import and export. Compare measured values with declared tolerances and verify on a calibrated display. |
| R5 | Choose preservation, local upscale or a separate redraw version. Approve reference frames and review flagged changes. | Model profiles and versions, reference sheets, structural controls, seeds, chunk overlap, memory limits, retry and unload. | On the target 32 GB GPU, compare short, boundary-length and long shots. Interrupt and resume. Record peak memory and throughput. Reject altered faces, acting, blocking, text, audio or cadence. |
| Q1 | Review a ranked list of picture issues, jump to each frame and assign or dismiss with a reason. | Per-detector confidence and thresholds, comparison regions, batch routing, recheck history and error rates. | Use labeled defects and clean examples for freezes, missing frames, combing, aspect, flicker, clipping, line loss and redraw artifacts. Distinguish intentional holds, cuts, flashes and fades. Verify holds survive a revision. |

For redraw, use an opt-in local workflow with per-shot manifests, pose and depth guides, approved first and optional last frames, overlap and seam review. Keep raw source color and hard Canny edges out of generative video conditioning. Test 80, 81 and 82 frames plus multi-window shots, adapting internal window lengths to the registered model. Preserve the exact delivered frame count, source aspect, original timing and audio. No interpolation to create extra motion. Record model unload between stages. A miss returns the shot to review with the conventional version intact.

### 4 · Language and accessibility

| ID | Easy path | Advanced controls | Acceptance example |
|---|---|---|---|
| L1 | Compare approved examples, confirm names, pronunciation and forms of address, and see the source episode. | Dialect and relationship rules, aliases, terminology variants, translation history and continuity reports. | Reuse a phrase with different speakers and meanings. Preserve context, flag inconsistent terminology and remove withdrawn examples from future suggestions. |
| L2 | Pick a subtitle track or listen and type. Review uncertain image text and timing against speech. | DVD bitmap OCR, crop and palette preview, forced-event flags, confidence, word alignment and manual anchors. | Test multilingual bitmap and text tracks, wrong labels, repeated lines, silence, signs and shifted clocks. Measure recognition and boundary errors against a human reference. Never accept uncertain matches silently. |
| L3 | Add a language or accessible track, position captions on the picture and resolve overlaps. | Parallel tracks, linked translations, style profiles, independent sound events, forced narratives, safe areas, collision and reading-speed rules. | Play simultaneous dialogue, a sign and an independent sound cue at 4∶3 and 16∶9. Verify two target languages, line wraps, reading time, glyphs, forced flags and positions in two renderers. |

### 5 · Recording, voices and mixing

| ID | Easy path | Advanced controls | Acceptance example |
|---|---|---|---|
| A1 | Calibrate a microphone, rehearse, punch in a line, compare takes and request a pickup. | Actor view, streamers, pre/post-roll, sample trims, take ratings, comp lanes, comments and splice crossfades. | Measure loopback, switch devices, interrupt recording, recover a take and audition every splice. Keep dry audio immutable and verify placements against the sample clock. |
| A2 | Choose a permitted character voice, audition delivery, set intent and compare with an actor recording. | Reusable cast profiles, authorized reference scope, emotion, intensity, pronunciation, pace, reactions, seed, model revision, expiry and revocation. | Withdraw a profile shared across episodes and projects while jobs are queued and running. Stop unauthorized generation, adoption and release. Retain evidence, flag prior deliveries for recall and allow a permitted replacement. |
| A3 | Identify available stems, compare a supplied effects bed and repair missing ambience using authorized material. | Channel inventory, local dialogue isolation, leakage checks, Foley markers, room tone edits and source comparison. | Isolate known dialogue and effects, measure leakage, inspect phase, audition missing sounds and require human approval of the effects bed. Preserve the original mix. |
| A4 | Balance voices, choose a loudness preset and audition the complete scene. | Noise reduction, room matching, per-character inserts, buses, automation, ducking, surround, downmix and DAW interchange. | Check channel identity, sample counts, stem recombination, true peak, polarity, loudness and mono compatibility. Independently reopen the session and audition transitions. |
| Q2 | Jump to missing speech, clipped audio, timing drift, terminology mismatches and caption collisions. | Compare source, transcript, captions, voice identity and mixes with adjustable thresholds and per-track reports. | Inject silence, leakage, missing effects, voice swaps, wrong terms, early cues and gradual drift. Measure misses and false alerts. Recheck repairs and block delivery on unresolved holds. |

Use supplied, authorized audio and preserve an original soundtrack option. A missing effects bed requires an editorial decision. Do not generate replacement protected music. Keep a fully manual actor workflow available without a model.

### 6 · Delivery and interchange

| ID | Easy path | Advanced controls | Acceptance example |
|---|---|---|---|
| D1 | Select preservation, screening, streaming, broadcast or localization. Preview included tracks, queue conversion and verify the result. | Versioned recipient presets, codecs, color, channel maps, metadata, sidecars, image sequences and batch retries. | Expose existing offline profiles in the app. Independently decode MKV, MP4, MOV, ProRes, DNxHR, MXF, FFV1 and numbered frames with timing metadata. Compare stream inventory, aspect, timestamps, samples and hashes where lossless. |
| D2 | Choose a destination editor or subtitle system. Explain unsupported characters, precision or channels before export. | IMSC, SCC, EBU STL, FCPXML, AAF, multichannel WAV and mapping controls alongside existing subtitle, BWF, EDL and OTIO support. | Round-trip every advertised profile through an independent reader and intended application. Check drop-frame boundaries, reel identity, lead, sample offsets, styling and Unicode. Refuse lossy substitutions without explicit review. |
| D3 | Choose a commissioning profile, build an IMF package and replace an approved component through a guided revision. | Composition timeline, component references, language variants, asset inventory, checksums, supplemental packages and validation report. | Validate with an independent analyzer, play the composition and a supplement against its base, reject a missing or wrong component and verify unchanged assets are reused. |

## First implementation milestone

1. Record each existing user action and its location, role, prerequisite, side effects and recovery path in Projects and Review. Check both HTML and runtime visibility. Include keyboard, pointer and touch access.
2. Start with filtered cue navigation. In [Review](../web/index.html), Previous, Next and Loop cue now share the same compact group. Check those controls with filters, narrow screens and character shortcuts disabled. Keep the common [view switch](../web/view.js) display-only.
3. Create the parity test described in [the test plan](suite-acceptance.md#first-browser-test). Extend it to one full Practice journey before adding feature groups. Record the baseline usability measurements before introducing new controls.
4. Deliver one small change at a time with operator instructions, regression cases and a rollback route. Review the actual diff and the recorded tests independently. Recheck fixes on the exact revision. Keep the [release checklist](completion.md) and feature results linked from the same candidate report.
