# Professional editing tools

[Product plan](product-plan.md) · [Operating guide](operations.md) · [Qualification](qualification.md)

These additions are for supervised testing. Use a disposable copy of a workspace first. Take a verified backup before the first launch. Startup adds edit_states and notebooks tables. Keep the backup for rollback to the prior build. A rollback restores the previous database and editions together into a separate location. Do not reuse a database that has since received changes with an older server.

## Project and source setup

Use **Use as template** on a project to copy defaults and optionally the series bible or episode titles. The new episodes are empty. Sources, job history, approvals, QC and performer permissions stay with the original project. **Production report** lists outstanding assignments, holds, job counts and referenced asset bytes. Repeated references count separately. The JSON contains private project names and assignments. The read-only endpoint is `GET /v1/projects/{project}/workload` in the existing Projects session. Its format is `studio-workload-v1`.

When confirming a source that carries text subtitles, optionally select one stream to extract. The reference job retains a plain SRT using the program timestamps. In English, check the extracted file and choose source or translated text. Every imported line needs review. Formatting may change. A forced flag on a stream does not identify individual forced lines. Unsupported image tracks still need OCR. Decline extraction and prepare separately if the text track cannot be decoded.

## Edit and recover

Open **History** to name a checkpoint before a change. Up to 20 named points survive restart. Remove only a checkpoint you no longer need. Undo and redo keep up to 30 saved draft changes per episode. Use Ctrl or Command with Z outside form controls. Use Shift with Z or Ctrl with Y to redo. Changing the draft after undo starts a branch. Wait for processing to finish before restoring.

Use **Compare** for changes since a named checkpoint. On the same prepared reference, recover one saved cue, a shot with matching boundaries or a previous performance. Audition it first. The current line and cast must still match the performance. Incompatible times and overlapping captions are rejected. Review affected approvals and performance choices.

Restoration creates a revision. A release needs new approval. Recheck affected stages, cast, take choices and effects permissions. Media are referenced in their existing editions. A checkpoint is not a backup. The QC notebook and shared terminology remain current across restores. A stale revision should be reloaded before attempting a save.

In **English → Draft recovery**, enable device storage only on a private workstation. The default recovery uses tab storage. Device storage persists unencrypted subtitle text in the browser profile. Device copies from other tabs appear separately. Recovering a copy preserves the original so that you can compare the two texts. Check the list for older copies after saving. Check the timing before saving any recovered draft, especially after a change of cut. Discard the draft and return to tab storage before leaving a shared machine.

## Picture and subtitle desk

1. In **Edit shots**, set cuts first. Name a protection region at the first visible frame, drag or type the coordinates and save the box. Move to a new frame, select the existing region as the motion key target and draw its new position. Save each key. Review intervening frames. The region holds at the endpoints. Tracks use linear interpolation of rectangle edges. Manually key direction changes. Use separate shots for occlusions. There is no automated tracking. Up to 16 keys per region and 48 per shot are accepted. Feathering operates outside the box. Conventional renders use a linear edge and neural renders use a blur.
   Optional FFmpeg repairs include weak deblocking, debanding, ringing reduction, luma speck removal, fine fixed grain and flicker correction. They are available only where the local filters are installed. Select a single repair per shot or bypass with conventional resize. For deflicker, the entire shot must fit the preview and contain 5 to 1200 frames. Confirm the cuts first. Review every flash, fade and fine drawing. A filter running correctly does not demonstrate that it improved the artwork.
   The shot inspection queue flags new black frames, large changes in clipped levels, luma jumps against quiet sources and possible freezes against moving sources. These screening checks sample every fourth pixel per axis within render segments. They retain the worst instance of each category per segment. Use the full-resolution viewer to confirm and record a disposition. A clean report still requires a motion review.
2. In **English**, focus the waveform. Use Home, End, arrow keys or J for a backward frame, K to pause and L to play. Change the track span to see shots, original audio, subtitles and chosen performances. **Compare frames & loop ranges** has synchronized crops of the browser review tiles. The range end includes the selected frame. Browser loops are rehearsal aids. Use frame stepping for exact boundaries. Markers and named ranges stay with the current picture in this tab. Change the layout and three transport letters under comparison. Those preferences persist in this browser for the episode. **Picture edit list** writes a reference video track for OpenTimelineIO or CMX EDL. EDL is limited to 999 shots at 23.976, 24, 25, 29.97 drop or 30 fps and a zero lead. OTIO stores the program lead as metadata. Relink reference.mkv, verify first and last picture on each edit and handle audio separately.
3. Wipe, opacity and amplified difference compare the source to treatment. Histogram, luma waveform, RGB parade and vectorscope sample the visible treatment crop. These are display RGB diagnostics. Compression, scaling, device color management and chroma resampling can introduce differences. Confirm defects with full resolution inspection and use calibrated instruments for final levels.
4. **Series bible** stores names, aliases, pronunciation, language, relationships, usage and cultural notes. Exact substring matches flag possible inconsistencies. **Find approved translations** in the subtitle editor compares normalized source text in up to 50 approved matches from other episodes in this project and source language. Query again after an approval changes. Check meaning in context and enter your own wording.
5. **Timing & draft exports** retimes a contiguous selection. Scale around its first in point, shift once, optionally quantize to frames and snap to saved shot boundaries or program edges within tolerance. Review the delta before applying. Out-of-range and overlapping cues are refused. Review downstream approvals. Source or English WebVTT and TTML drafts require wording for every selected cue. A signs-only draft is not a verified forced-narrative track.
6. **QC** records a frame on the active reference, department, owner, deadline and comparison or repair details. Filter by owner, track or status. An open hold withdraws release approval and blocks approval even after an undo. Submit the repair for recheck, inspect it and post evidence when closing. Changing cuts keeps findings attached to their original reference. The QC and bible JSON downloads contain private project information. They stay separate from delivery.

## Voice

Open **Actor rehearsal** in a session. Choose lead, tail, repetition and optional three rehearsal beeps. Beeps require three seconds of available picture. Use headphones. Stop rehearsal before recording. The recording path uses muted picture and a visual streamer. Automatic tail stop is optional and uses a browser timer. Trim and audition takes on the sample clock. Check hardware latency and room bleed on each physical device. A fake microphone pass does not certify production hardware.

After assigning an approved effects stem, open **Balance → Mix options** for 24-bit mono character stems, 0–18 dB of effects ducking and optional −16, −23 or −24 LUFS checks. Targets use a project tolerance of 1 LU. Confirm the commissioned target separately. Ducking follows selected take intervals, including silence within takes. The envelope ramps down over 50 ms and back over 250 ms. Overlapping takes do not compound reduction. Up to 32 full-length character stems include take gains. Sum them before applying the dialogue bus gain. The effects WAV stays dry. The mix receipt includes the bus settings. A stereo correlation below −0.6 prompts a polarity check. Listen for shorter problems and verify mono compatibility.

## Local conversion

Keep the detached manifest SHA-256 shown in Delivery. Verify the downloaded ZIP and extract the package into a separate directory. With the checkout as working directory, run the command copied from **Verify the ZIP offline**, adjusting the two directory names. Use a new destination under an existing managed output directory. Run `python -B -m tools.export_profile --help` for usage.

| Profile | Picture | Audio |
|---|---|---|
| preservation | FFV1 MKV | 24-bit PCM |
| screening | H.264 MP4 | ALAC, check player support |
| editing | ProRes 422 HQ MOV | 24-bit PCM |
| dnxhr | DNxHR HQ MOV | 24-bit PCM |
| mxf | DNxHR HQ or intra MPEG-2 4:2:2 for anamorphic 720 × 576 at 25 fps | 48 kHz mono or stereo PCM |
| frames | Zero-based RGB PNG files | Separate BWF tracks |

For non-square PAL pixels the MXF preset selects intra MPEG-2 with a 50 Mbps target. This preserves the native raster and display aspect on tested 4:3 material. The tested DNxHR MXF path lost the pixel aspect flag. Check the encoder options and display aspect recorded in conversion.json before accepting a derivative.

Every profile includes 24-bit broadcast WAV files, any verified SRT and ASS sidecars and a conversion receipt. Keep them together. PNG sequence timing and aspect come from the receipt. Unsupported codecs, geometry, missing tracks and timing or hash mismatches stop publication. Disk admission uses a conservative uncompressed estimate. A conversion is a new derivative. Confirm the source approval is still current and review in an independent target application before using or releasing it. No delivery service is contacted.

## Interchange regression

Run `python -B tests/interchange.py` with OpenTimelineIO 0.18.1 and otio-cmx3600-adapter 1.0.0 in the test environment. This optional local test checks exact frame indexes through two independent timeline readers. Always check drop-frame labels at a non-tenth minute and at ten minutes. Set both the FCM header and the frame separator. The CMX reader can interpret colon-only labels as non-drop even when the header says drop. The test also checks WebVTT through FFmpeg and parses TTML timing and multiline Unicode content. XML parsing does not certify a commissioning profile.

## Qualification still required

| Plan | Remaining work |
|---|---|
| E1–E6 | Broader revision diff, multi-tab draft conflicts, all-form recovery, full shuttle controls, dual display, archive, relinking, reconform and clean-machine trials. |
| R1–R5 | Polygon and automated tracking, uncertainty display, measured defect repair, scratch and grain tools, shot matching, grading, calibrated scopes, model-driven redraw and sustained GPU tests. |
| Q1–Q2 | Integrate automated detectors with findings, measure false positives and missed defects, verify challenging dialogue, faces and crowd motion on approved source material. |
| L1–L3 | Editorial review across dialects, bitmap OCR, complex text import and speech alignment, parallel language tracks, placement, style profiles and full SDH workflows. |
| A1–A4 | Real booth loopback, sample-accurate punches, take comping, auditions and ratings, reusable voice profiles with consent lifecycle, separation, ambience and multichannel engineering. |
| D1–D3 | In-app conversion queue, target-specific compatibility and external interchange tests, IMSC, SCC, STL, NLE/DAW timelines, AAF and IMF package authoring and independent validation. |
| C1–C3 | Team inbox, mentions, annotations, conflict resolution, project-specific permissions, forecasting, webhooks, scheduled recovery and distributed workers with deployment drills. |

Use the acceptance table in the plan for release decisions. These workflows are incomplete until those checks are recorded.
