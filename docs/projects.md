# Restore a new episode in Projects

[Restoration Studio](../README.md) / [Operations](./operations.md)

Start Projects as described in the [quick start](../README.md) and open [the local desk](http://127.0.0.1:8777/).

**First trial.** Choose **New project**, use a short progressive movie with sound, select **Manual** and **Restored picture and original sound**. Analyze the source. Review the picture and sound before building the reference. Try a five-second conventional sample at source height. Use **Review shots** to inspect a small face at full size and in motion. Approve the sample only if it passes, then render and check the whole clip. In **Delivery**, stage and verify the MKV. Play the downloaded file in two players. Leave it unsigned if any check remains open.

## Choose a view

The **Easy** and **Advanced** buttons change the display. Neither button submits a draft, starts a job, switches AI on or changes an approval. The operating modes are Manual, AI-assisted and Automated. A change of operating mode can invalidate existing approvals. Read the confirmation before changing it.

- **Easy** offers guidance at each step, points out optional work and provides a link back to the next required stage when available. Review explains the selected panel.
- **Advanced** puts project counts, queue and disk usage in view. Within an episode, check the revision, deliverable, analyzed source format and cue count above the controls. Review has a taller waveform and buttons for moving between matching subtitle lines or repeating a line.
- Each browser origin remembers its display preference when storage is available. Separate ports have separate preferences. Already open tabs keep their view until reload. A restricted browser may forget a preference.

### Find work and keep your place

Search the project library by title or spoken language. **Resume** opens the most recently visited episode in this tab at its next workflow stage. It does not recover unsaved edits or a playhead position. Open the project itself to filter episodes by status.

Choose the magnifier or press **Ctrl+K** (**Command+K** on Mac) in Projects. Search for a project, episode, job stage or Activity. Use the arrow keys and Enter to open a result. Escape closes the list. Navigation still checks for unfinished drafts. Finish a recording or transfer before moving on.

In Review, Tab to **Skip to review panels** to jump past playback. In Subtitles use **[** or **]** to jump to an earlier or later matching cue start. A cue must have a displayed frame. Use **Loop cue** in Advanced to hear a selected line repeatedly. **Stop loop** or seek to leave the repeat range. In the Review guide, clear **Enable character shortcuts** to turn off single-character commands. Standard controls and arrow keys remain available.

## Work through the built-in sample

On the empty desk or in **? → Studio guide**, choose **Try a sample → Open practice project**. This creates a separate local Manual project called **Practice · Timing and detail**. No episode, account, microphone or model is needed. Repeating the action reopens the same example. The clip exercises the controls and sync. Real footage still needs its own review for animation quality.

1. Choose **Analyze source**. Watch the moving square and listen at a comfortable level. Three quiet clicks coincide with flashes. Confirm a progressive 320 × 240 source at 25 fps. Build the lossless reference and check that it contains 150 frames and 288,000 audio samples.
2. Continue to **Picture**. Choose **Edit shots** to examine the proposed cuts at frames 50 and 100. Leave the defaults in place or save the correct boundaries. Set **Seconds** to 5, then choose **Create sample**. Inspect all three shots and check each pair of held frames in motion. The bottom-left outlines increase from one to three. The square reverses only in the middle shot. Repeat the checks after rendering all six seconds.
3. Continue to **English → Load practice subtitles**. Step to 400, 2,400 and 4,400 ms. Check that each line appears with the flash and accurately describes the movement. Review the three lines, then prepare English review and confirm only your own observations.
4. In **Delivery**, stage the MKV. Verify the full six seconds, three subtitle cues and original sound. Practice approval is optional. Use a new project for actual restoration work.

## Choose how to work

| Mode | Who starts work | What remains yours |
| --- | --- | --- |
| **Manual** | You initiate each step. Conventional filters, measured frame and sample clocks, and actor recordings work without AI. | Set the treatment and shots, supply the translation, select and place takes, check and sign each version. |
| **AI-assisted** | You choose individual local operations where registered. Each draft can be compared, changed or declined. | Review every change. The application never adopts wording, selects a performance or authorizes distribution for you. |
| **Automated** | After the reference, save the settings and choose **Review automation**. Confirm the specific recipe, assets, operator and any requested providers. Processing continues between decisions. | Confirm the source, inspect picture and language, clear uncertainty, authorize the cast, select takes, approve the mix and inspect the export. |

An automated episode can use a conventional picture treatment. Select transcription, translation and stock voices separately. An unavailable requested model stops that work. The mode at the top of the episode changes future work on that episode. Changing mode clears dependent approvals. Existing editions stay in **History**. Returning to Manual also removes active neural picture treatments, synthetic assignments and AI draft jobs. Check the retained wording and its provenance before using it.

Compare each AI treatment against a conventional render before approving it. Reconcile the exact program clock before importing earlier cues.

## Add one episode or a batch

1. Choose **New project**. Enter a name, spoken language and first episode. The language records what you intend to check. It cannot identify a soundtrack. Choose the intended deliverable and mode. Expand **Local tools** to see disk space, media tools, DVD navigation and registered providers.
2. For one episode, drag a file onto **Source**, use **Choose file**, or choose **Open inbox**. Uploads make a private copy. The inbox reads its original in place. Leave it connected and unchanged for later jobs and backup. The source hash can take several minutes for a disc.
3. For a batch, check **Start with a batch from the inbox** or open an existing project. Choose **Add from inbox** and select up to 40 files. Search by filename and use **Select visible** to build a batch. Changing the search keeps previous selections. Check the selected and hidden counts before importing. **Clear selection** clears the entire batch. **Analyze movies after import** can queue probes. For one new ISO, **DVD title numbers** accepts known programs such as `1-3, 5`. This creates four unconfirmed entries pointing at the same verified file. Leaving it blank creates one. Title numbers refer to DVD programs and can include extras. Check each entry separately. Movies can start analysis automatically. DVD images always wait for you. Duplicate content is reported individually. To use another title on the same disc, choose **Add episode** and select the same image explicitly.
4. On an authorized, unencrypted DVD image, set **DVD title**, **Angle** and **Audio track**. Choose **Analyze source**. In the preview, check the opening shot, title card, episode order, lip sync, spoken language and credits against the original. Use **Change program or audio** to correct the selection. A label of `und` means unconfirmed.
5. Confirm motion and field order on a moving shot. Inspect the first, middle and last sections and transitions. Compare the field previews when available. Use paired fields only when they belong to the same picture. Bob preserves the field motion rate. A single-rate deinterlace trades motion resolution for the source frame rate. Use film-cycle removal only for a continuous, verified 3∶2 cycle at the selected phase. Escalate mixed material to a separate reviewed conform.
6. Use **Build lossless reference** after confirming the decision. A tail adjustment of up to 500 ms is a separate opt-in. Inspect the end and record the reason before allowing one. Save **Clock record** with source and reference ticks. Keep the original image or movie separately.

For a DVD, check the title, angle, soundtrack and display aspect. Confirm cadence using moving footage before labeling the source progressive.

## Find the next episode

In a series, the approval bar counts released episodes across the project. Use **Need attention**, **Awaiting review** or **In queue or running** to see that group across all episode names. These shortcuts clear the search and keep the sort order. The current stage estimate uses elapsed server time and reported completion after 15 seconds and 5% progress. It can change with scene complexity. It excludes queue waits, future stages and human decisions.

When there are at least two episodes, use **Find episode** to search names or numbers. Set **Order** to **Episode name** for numeric order. **Needs review** shows work waiting at a review step, including a source awaiting confirmation. **Needs attention** includes picture repairs, blocked automatic work and recent failed or interrupted jobs for the current revision. Check **Activity** for earlier failures and retry options. **Other work** includes new episodes and approved samples waiting for a manual render.

A project remembers its own filters while the tab stays open. Return from an episode with the project link or browser Back. Select **Clear filters** to see everything. A reload clears the filters. Filtering never changes the queue, approvals or episode files.

## Protect detail before rendering

Open **Picture → Edit shots**. Confirm suggested cuts, split missed cuts and join false positives. Use **Go to frame** to inspect a drawing. Looking around leaves the saved treatment intact.

**Keep a small face or fine lettering.** Draw around the feature or enter its source pixel coordinates. Cover its entire path through the shot. While a box is pending, choose **Protect region** to add it or **Clear box** to discard just that box. Confirm its name and coordinates in the list. You can now change frames. Split the shot if a single rectangle would cover another moving subject. **Save shot decisions** commits the changes. Reopen the shot to confirm the region is still listed before creating another sample.

For a wide shot, zoom in on small faces. Check eyes and mouths in motion against the conventional resize. Recheck protective regions after every cut.

1. Begin with an ordinary resize. Keep the original display aspect. Source height is a useful control. An increase in pixel count alone proves nothing about recovered detail.
2. For a local neural treatment, begin at the conservative 35% contribution and keep a conventional control. The sample includes a conventional comparison where the treatment differs. Inspect **Compare pictures** in motion and **Inspect at 100%** for individual pixels. Stored anamorphic pixels may look different from the display-corrected player.
3. Check every shot. In a crowd, count visible eyes, brows and mouths, then check gaze and opening or closing across frames. In action, trace fingers, weapon tips, occlusions and the first frame after each cut. Check ink, textures and signs at normal speed and still. Revisit flagged locations even when the rest looks sharp.
4. If a face loses an eye or changes expression, reject that treatment. Protect the source, lower model contribution, use a conventional override or provide a reviewed correction. Inspect adjacent frames and matching frames across the next cut. Keep the failed candidate for comparison.
5. For an external shot, use **Use a corrected shot**, upload the complete progressive shot, assign it under **Edit shots** and record its origin. Match the full range, aspect and timing. Sound always comes from the chosen original. Keep creative redraws separate from preservation copies.
6. Choose **Review shots**. The list follows your saved cuts, or the detector’s suggestions until you edit them. Without cuts, review the whole range. For a sample, only the part inside the sample is present. Frame numbers refer to the lossless reference and start at zero. If the detector stopped early, correct the cuts before rebuilding. Split a program with more than 2,000 actual shots into shorter sections.
7. Start with flagged shots. Click a small face in either picture or choose **Inspect detail**. The matched square views use the program display aspect, so the same location stays comparable on a 4:3 DVD and its resized treatment. Use **Zoom in** to move from 4× to 8× or 16×. Focus the detail panel and use the arrows to pan, with Shift for one source pixel. Step frames to check whether eyes, fingers or background features disappear. The position stays fixed within the shot. Reposition for moving faces. Open each marked frame, then use **Show 100%** and pan both views together. Check **First**, **Middle**, **Last**, and **Watch in motion**. The marker changes to **Viewed** when the pair loads. It cannot judge the drawing. Record a finding even if you accept a flag. Check unflagged shots as carefully as flagged ones.
8. Use **Needs repair** for a defect. Record the frame, feature, motion and correction to try. Return later through **Review shots**. A repair blocks approval until you check the correction or explain why the earlier concern was resolved. Editing cuts, regions or treatments creates a new comparison after rendering. Previous decisions stay in History. A changed version needs its own checks.
9. Use **Checked & next** after checking each shot in motion. Sign the entire sample separately. In Manual and AI-assisted, choose **Render picture**. In Automated, the approved recipe queues it. Repeat every check on the full render. A sample approval never signs the full picture.
10. Use **Shot report** to save the private JSON record alongside the edition. It includes both file hashes, source-frame intervals with an exclusive end, warnings and the current decisions. Reports can be partial. For a final report, confirm the approval and checked count. **Reopen checks** clears the active comparison’s sign-off and any dependent delivery after confirmation. Older approvals without individual shot records remain labeled as such.

Keep separate preservation and viewing copies. The comparison player is a proxy. Use the picture record, source and lossless references for preservation checks.

## Write and time the English

**English** uses the file clock. Frame indexes start at zero. A cue includes its start and excludes its end. One frame at 25 fps is 40 ms. If picture starts at 200 ms, picture frame 10 starts at 600 ms. Do not shift a timed file to picture zero or snap all imported times to the nearest frame.

- **Mark in** and **+1 frame** follow the displayed picture. A pause at 431 ms in a 25 fps clip starting at zero shows the frame at 400 ms. The next frame starts at 440 ms. Use **Mark out** for the first excluded frame, or mark out at the end of playback to include the last frame. If you mark out first, the editor proposes up to two seconds of available space before it.
- **Import SRT** accepts plain UTF-8 with millisecond timestamps. Projects and the Review importer both report a missing separator by file line. Extra blank lines between cues are fine. If Studio reports a missing separator, add a blank line before the indicated cue number or time range, then import again. The prior draft stays in place if parsing fails. Keep the original. Match the cut, opening, recap, dialogue, closing and credits. **Add subtitle**, waveform marks, exact entry, **Split cue** and **Merge next** cover manual spotting. **Keep draft** is tab-local. **Save subtitle** commits the change. After a split, check both source and dub fields by hand. When rejoining lines, the editor keeps matching direction notes once. Check repeated words against the original audio.
- Use **Filter cues by check** to separate approval blockers from timing, reading, sign and missing speaker checks. A cue can appear under several checks. Counts in the menu cover the whole episode. The count above the list reflects both the selected check and the search. **Clear filters** restores the complete list.
- In the editor, **−1f** and **+1f** move one endpoint to the previous or next frame boundary. In either time field, Shift+Down and Shift+Up do the same. Imported milliseconds stay exact until you adjust them. **Preview cue** plays your unsaved text on the rendered comparison with up to half a second of surrounding audio on each side. The out time is the first instant without the caption. Editing stops playback. Your timeline position and marks stay where you left them. Before rendering, use the timing checks and exact millisecond fields.
- **Save & next** saves one existing cue and opens the next matching cue in time order. It stops at the end of the filtered list. Check the full list again after moving a cue or changing a gap. Saving never signs off a cue. A gap under two frames calls for review. An overlap must be corrected before saving. Cues with missing English, unresolved wording or less than a frame of screen time prevent approval.
- Save spellings, family terms, honorifics, place names and techniques in **Names & translation notes**. Transcribe the actual selected audio. Use earlier episodes to check continuity. Distinguish Cantonese and Mandarin. Keep the spoken reading, English subtitle, speaker, dub adaptation and direction separate.
- When available, **Transcribe locally** and **Suggest English** create review drafts. Listen before choosing **Use as working draft**. Check every line against the waveform and the scene. Mark unclear words for bilingual review. Never use a model's confidence as a timing decision.
- Start around 17 characters per second. Review anything over 20, more than two lines or 42 characters per line, durations outside 833–7,000 ms, and gaps shorter than two frames. These are review prompts. Match the destination specification. Record sign placement and reading-speed exceptions. A missing translation, unresolved wording, overlap or duration below one picture cannot pass as finished English.
- Choose **Prepare English review** and **Review with picture**. Use **Read proposals** to inspect a note and apply selected changes explicitly. Have an independent bilingual reviewer check meaning, speaker attribution, formality, reading time and cuts. After edits, prepare another review and approve that edition.

### Bring forward speaker notes

An SRT carries text and times. It omits the speaker, source-language wording and whether a line is spoken, sung or printed on screen. To carry these details forward from a matching Studio review, work on a **fresh import before editing**.

1. In **English**, select **Import SRT**, choose the timed file and press **Use SRT**. Preserve any current work separately before replacing it.
2. Select **Add speaker notes**. Choose the private review library's `catalog.json` (up to 16 MiB). The browser searches locally. Only the selected item's clock, identifiers, wording and relevant notes go to Projects. It needs exactly one cut with the same frame count, rate, shape, picture lead, duration, text and cue times.
3. Check the edition, counts, episode and soundtrack against the source. The preview includes a line for each type present, including songs and signs. Two tracks can share a clock while saying different things. Close the preview to leave the draft untouched. If they agree, confirm the match and select **Add notes to draft**.
4. Check speaker aliases, inner thoughts and narration by ear. The program separates songs and signs from spoken parts. Verify sign placement and reconstruct styling explicitly. The original SRT, English lines, cue identifiers and timings stay intact. The new notes are working material. Recordings, cast permissions, earlier ASS styling, review decisions and approvals stay separate.

If no cut matches, several match, a source line is missing or the draft has edits, preserve the draft. Compare the two versions side by side. Enter verified details manually or use an untouched import in a separate episode. Never shift a clock, trim a scene or discard an edit just to force a match.

Save the SRT for millisecond interchange. Studio chooses ASS centiseconds that preserve the first visible and first excluded picture of each cue. Verify styling, placement and timing in both target players. A legacy review with different styled boundaries needs a fresh English review before restaging. Previously approved files stay unchanged.

Some high frame rates have picture intervals shorter than 10 ms. When ASS cannot match the intended frames, Studio preserves the SRT, omits ASS and identifies the limitation in English and Delivery. Open **Checks** for the affected cue numbers. Disable styled embedding to continue or edit those cue times and repeat English approval. The portable manifest records `"omittedASS": "timing"` for SRT-only English packages. Use the matching version of `tools/verify_delivery.py` to verify them.

## Record, direct and mix

Choose **Recording sessions** for a script grouped by character. Expand a character to review credit, pronunciation, permission scope, timing, line length and direction. The sheet distinguishes missing recordings, current takes to audition and selected performances. Choose a specific line or **Work on these lines**. **Next missing** follows the character until their takes are selected. **Next character** moves to remaining work. **All characters** restores script order. The mix and approval checks always cover the whole episode.

To correct an unassigned line, open English, choose **Missing speaker** and check the dialogue against the source. Changing the script or performer requires a new check. A character filter never grants permission for recording, generation or release.

Use **Voice** after picture and English approval. For each spoken cue, assign a character, direction and optional spoken adaptation. Keep the actor or profile credit, pronunciation, scope and permission record. Use a stable cast sheet across episodes. Audition dialogue, exertion, whispering, emotional reversals and interaction with other characters. Directors should check the performance arc in context.

| Work | How to do it |
| --- | --- |
| Actor | Select **Cast performer → Studio actor**. With consent and headphones, choose **Record line**, then **Stop & save**. Alternatively **Import take** from the studio or DAW. Keep the original and session label. A failed upload has a local recovery path. Download before clearing browser storage. |
| Local voice | Use a cleared stock profile with explicit authorization for this episode and use. Review-only audio cannot enter the approved mix. Automated generation also requires a separate opt-in for this character, plan and signed script. Recheck permission after a change. |
| Timing | Use **Audition with picture**. Check initial consonants, breaths, final syllables, silence and overlaps. **Use detected onset** proposes placement. Check gain, trim, tail and offset, then **Select take**. Rerecord overruns or revise the spoken adaptation and repeat language review. The app does not animate mouths or decide acting quality. |
| Mix | **Mix & sign off** can preview dialogue before a music and effects stem exists. Supply a licensed dialogue-free stereo WAV or FLAC from file zero, including any lead. Confirm the full sample count on screen, then **Use stem**. Studio calculates that count from the exact picture end at 48 kHz. For 100 frames at 24 fps from file zero the count is 200,000 samples per channel. Even a one-sample overrun needs review. Check dialogue and stem levels, sync, peak headroom and the actual delivery loudness target. Listen to the full mix on monitors and headphones. |

Keep the original sound selectable. Separate the dialogue, effects and English mix stems. Review each missing, clipped, late or unauthorized line. The application flags true peak above −1 dBTP. It cannot set a universal loudness target for different outlets. The director and mixer confirm the exact result. A dry preview is useful for decisions and cannot serve as the approved English mix.

## Verify and deliver

In **Delivery → Change settings**, choose original sound only, English subtitles, or English subtitles with a dub. Label the original only after listening. If required, embed styled ASS alongside SRT. Changes clear dependent approvals. Automated work stops when the approved recipe changes.

1. **Stage and verify MKV** builds a separate local file. The application checks decoded picture order, timestamps, selected streams and defaults, original sound, cue content, sample coverage, boundaries and seeking. English dub delivery uses lossless 24-bit stereo FLAC at 48 kHz. The original plays by default.
2. Download the review copy and its verification record. On two independent players, switch every track, seek across cuts, compare start, middle and end and watch the complete export. Check lips, signs, quiet tails, final credits, small faces and every prior exception. Verify the downloadable file hash.
3. Record the reviewers, players, exceptions and authority for the destination. Approve only if all are satisfied. Save the approved MKV, SRT, available ASS, stems, verification record, decision log and input evidence together on protected storage. The desk never publishes externally.
4. For a portable copy, choose **Save delivery ZIP** in the signed version. The archive includes the exact approved `master.mkv`, the English `english.srt` and any timing-compatible `english.ass` when English is requested, and `manifest.json`. The original sound and any approved dub are inside the MKV. It excludes private decision records, verification logs, unselected takes, stems and source folders. The package still contains the final performance and subtitle text. Protect it accordingly. Keep the full private backup separately.
5. Open **Verify the ZIP offline**. Copy the manifest SHA-256 from that screen to a separate trusted record. Run the included Python verifier on the receiving computer. It reads without extracting the files. Use the manifest hash, which covers every selected file and its size. The MKV hash covers the movie alone.

~~~powershell
$package = Read-Host 'Path to the downloaded ZIP'
$expected = Read-Host 'Manifest SHA-256 from the signed Delivery screen'
python -B tools/verify_delivery.py $package --manifest-sha256 $expected
~~~

Expect a zero exit code and `"verified": true`. A missing file, interrupted download, changed content, or mismatched receipt fails the check. Reopen the signed delivery and obtain a new copy if verification fails. A later edit invalidates the old download link. Previously saved files remain on disk. A hash comparison checks content against your trusted record. It cannot grant rights or replace a current release decision.
4. Use **History → Use a copy** for revisions. Editing a cue, mix or earlier treatment clears dependent decisions. Keep the previous export until the replacement is independently checked. A stale or earlier version stays a review copy unless signed again.

**If work stops**, open **Activity**. Pause prevents the next job from starting. Cancel stops the current job or removes that queued attempt. A cancelled episode stays held while independent work can continue. Check the reason, then resume the episode or retry the exact settings. A temporary file-busy failure can retry once. An artistic defect requires a new decision. For interrupted workers, low disk, backups or rollback, follow [Projects operations](./operations.md).

[Back to Restoration Studio](../README.md)
