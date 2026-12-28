# Restoration Studio product plan

[Completion sequence and release checks](completion.md)

[Professional suite delivery plan](professional-suite.md) · [Easy and Advanced acceptance tests](suite-acceptance.md)

[Installed tools, usage and remaining qualification](professional-tools.md)

Baseline aebcbc2074bf · December 2026 · [Current qualification](qualification.md)

This plan defines the intended scope. Inclusion here does not mean a feature is installed or has passed. Track the tested commit, operating system, fixtures, failing cases and exclusions in each release report. Count a workflow complete only when its users can perform it from the app, recover from interruption and verify the result outside the originating editor.

## Product rules

Keep Easy as the guided path. Advanced exposes the same underlying state, clock, media and approvals. Basic work stays local and usable without models. AI-assisted changes are proposals. Automated work stops at uncertain or irreversible editorial decisions. No source overwrite, invented frames, unreviewed performance or automatic publication. Preserve original soundtrack selection, edition lineage, performer authority, approved content and receipts. Use exclusive out points and exact rational clocks. Every destructive change needs a preview, a visible undo path and clear downstream effects.

## Delivery order

Work from the top down within each dependency. Independent format and validation tasks can proceed while equipment tests are pending. Each release needs the earlier regression suite, a fresh source extraction, accessibility checks in Easy and Advanced and an updated operator guide. Stage migrations on a disposable copy. Back up before upgrading a production workspace and restore to a separate location for rollback.

### 1.0 · Safe everyday editing

| ID | Build | Prove before closing |
|---|---|---|
| E1 | Episode edit history, undo and redo, named checkpoints, revision comparison and change summaries. Support individual cue, shot and performance restoration and selective rerender. | Exercise a branched history across reloads, concurrent tabs, failed edits, active jobs and stale approvals. Never restore a revoked release through undo. Check reuse of untouched neighbors. |
| E2 | Automatic recovery of unfinished forms, autosave, recovery of failed transfers, crash-safe drafts and explicit discard. | Interrupt the connection and restart between edits. Match workspace, edition, operator and field ownership. Conflicted drafts must remain distinct. |
| E3 | Shared zoomable timeline for source, restoration, subtitles, dialogue and original audio, playhead, waveform, scrub, frame stepping, markers, named ranges and multiselect. J/K/L shuttle and configurable keyboard commands. | Test first and last frames, nonzero lead, six frame rates, adjacent cues, long episodes, overlaps and keyboard-only control. |
| E4 | Persistent workspace layouts, full-screen distraction-free viewing and detachable synchronized second viewer. Keep dialogs, selection and focus usable on narrow screens. | Test 320–1440 pixels, two displays, zoom, assistive technology, detached-window loss, background playback and reconnect. |
| E5 | Project duplication, templates, per-project archive/restore, media relinking by identity, asset sharing, dependency map and automatic reconform onto new cuts. | Move identical media, reject wrong assets, test inserted/removed scenes, variable offsets and ambiguous matches. Preview changed shots, lines and takes, retain unaffected work and require review of moved material. |
| E6 | Simplify setup, capacity estimates, missing tool diagnostics and source confirmation. | From a clean installation take Practice and one real episode through delivery. Verify a second player and independent restore. |

### 1.1 · Restoration and quality

| ID | Build | Prove before closing |
|---|---|---|
| R1 | Track protected regions over time with keyframes, polygons and feathering. Include eyes, mouths, crowds, fingers, weapons, lettering and costumes. | Track occlusions, fast action and camera pans. Stop at cuts, show uncertain regions and allow manual correction. Check native detail and expression over the full shot. |
| R2 | Linked zoom, wipe, overlay, synchronized split view and difference maps. Offer original-detail recovery, lower treatment strength, regional protection, regeneration and external repair with a reason. | Confirm identical frames produce no residual, injected damage is located correctly, mismatched sizes respect aspect and treatment changes revoke dependent approvals. |
| R3 | Selectable dust and scratch repair, temporal flicker reduction, grain analysis/removal/reapplication, deblock, dering, deband, line-art preservation, blended-frame diagnosis and recovery. | Compare each defect against a known clean reference, inspect fine lines, texture and moving faces. Log exact filter parameters, avoid duplicate interpolation and allow bypass by shot. |
| R4 | Color wheels, curves, shot matching, reference stills, histogram, waveform, vectorscope and RGB parade. | Check known ramps, bars, matrix, range, transfer and clipping. Warn on unsupported transfers. Confirm source and export on calibrated displays. |
| R5 | Optional local generative redraw with approved references, deterministic manifests, structure controls and overlap handling. | Review compositional drift, eye direction, proportions, lighting, background texture, seams, camera motion, line shimmer and cadence against the conventional control. Test model unload, cancellation and sustained VRAM. Keep redraws separate from preservation editions. |
| Q1 | A common QC list with severity, time, track, comparison, proposed repair, ownership, disposition and recheck. Video checks include black or frozen sections, dropped or repeated frames, interlace, aspect, flicker, clipping, line loss and generated artifacts. | Compare defects with source holds, fades, duplicate drawings, intentional flashes and scene changes. Measure false positives and misses. Block release on unresolved blocking issues. |
| Q2 | Audio checks for clipping, noise, silence, drifting sync, phase, loudness, dialogue leakage, missing effects and voice inconsistency. Caption checks for missing speech, translations, CPS, timing drift, positioning, cuts, character and terminology mismatch. | Inject measured offsets, clipping, reversed phase, missing cues and name changes. Distinguish technical detections from questions for a listener or translator. |

### 1.2 · Series localization

| ID | Build | Prove before closing |
|---|---|---|
| L1 | Series bible, glossary, characters, aliases, relationships, pronunciations, dialects, martial arts vocabulary, cultural and historical notes, continuity and speech patterns. Translation memory from approved lines with episode attribution and candidate comparison. | Resolve two aliases, spot inconsistent terms and preserve distinctions between Cantonese, Mandarin and translated names. Never replace a line silently. Test withdrawal of an approval. |
| L2 | Discover embedded tracks, extract text, read DVD bitmap subtitles with local OCR and flag uncertain glyphs. Align transcripts to speech. | Compare text and bitmap fixtures, forced flags, palettes, offsets and missing tracks. Review OCR against the bitmap and speech by ear. Preserve original files. |
| L3 | Bilingual editing, parallel languages, style profiles, bulk shift and stretch, snap to shot changes, positioning and collision checks. Separate dialogue, SDH, speaker labels, sound descriptions, signs and forced narratives. | Test multiple scripts and line breaks, gaps, cuts, overlaps, safe areas, mixed directions and language-specific reading speed. Round-trip original and translated captions independently. |

### 1.3 · Voice direction and mix

| ID | Build | Prove before closing |
|---|---|---|
| A1 | Character sessions, dedicated actor view, three-beep cue, countdown, streamers, variable pre/post-roll, loop and punch recording, take ratings, comments, comping and pickup lists. | Verify cues and beeps stay out of recorded media. Measure real microphone loopback and device latency, switch profiles, recover disconnects, compare takes and audition every splice. |
| A2 | Persistent cast profiles, auditions, emotion, intensity, pace, pronunciation, breaths, reactions and duration suggestions. Record model revision, seed, usage scope, consent and withdrawal. | Check cross-episode voice consistency and lip timing with a director. Expired or withdrawn approval must stop generation and delivery. Preserve manual alternatives and unprocessed takes. |
| A3 | Inventory original channels and stems, import authorized material, support local dialogue isolation on supplied mixes, identify missing effects, restore ambience manually and compare with source. | Test stereo and surround fixtures, leakage, phase, missing Foley and dialogue-only passages. Require a fully reviewed effects bed. Preserve the original mix and never synthesize missing protected music. |
| A4 | Per-character tracks, multitrack edits, EQ, compression, de-essing, reduction of noise, room matching, automation, ducking, surround routing, phase and sync analysis, loudness presets and DAW interchange. | Verify stem summing, channel maps, headroom, true peak, sample count, timing, room continuity and independent DAW reimport. |

### 2.0 · Delivery, collaboration and operations

| ID | Build | Prove before closing |
|---|---|---|
| D1 | Reusable presets for preservation, home servers, streaming, broadcast and localization. Retain MKV, SRT, ASS and verified ZIP. Add MP4, MOV, ProRes, DNxHR, MXF, FFV1 archive and numbered image sequences. | Gate by installed codec and target support. Independently decode, count frames and samples, compare timing, pixel format, metadata, channel layout and hashes. No silent stream drops. |
| D2 | WebVTT, TTML, IMSC, SCC and EBU STL. Broadcast WAV, multichannel WAV, individual stems, OpenTimelineIO, EDL, FCPXML and AAF. | Report unrepresentable characters or timing before export. Validate each profile, drop-frame boundaries and track offsets. Round-trip with independent subtitle, editing and audio applications. |
| D3 | IMF compositions and supplemental packages. | Select a commissioning profile, validate with an independent analyzer, test replacement components and playback in a compatible system. |
| C1 | Assignments by department and person, deadlines, filtered work queues, frame threads, drawn annotations, mentions and notifications, independent approvals, concurrent change resolution and per-project permissions. | Test simultaneous editors, conflicting edits, permission changes, multi-step rejection, reassignment and offline recovery. Require explicit configuration for external notifications. |
| C2 | Production reports, workload and storage forecasts, documented integration APIs and webhooks. | Compare counts to the ledger, validate idempotent delivery, outage retries, duplicate handling, version changes and redaction. |
| C3 | Distributed workers, resource-aware GPU scheduling, admission control, scheduled backups and recovery drills. | Prove lease expiry, single publication, restart after host loss, GPU exclusion, storage backpressure, deployment, monitoring, restore time and rollback on isolated infrastructure. Maintain the single-writer default until qualified. |

## Evidence and acceptance

Use synthetic media and generated signals for automated tests. Record the exact commit and distinguish unit, integration, browser, device, external application and human acceptance. Required reviewers include a restoration artist, bilingual editor, director, mixer, accessibility tester, independent approver and deployment operator for their respective scopes. An absent environment leaves the affected check open. Preserve previous passing evidence by revision. No sign-off is inferred from this plan.
