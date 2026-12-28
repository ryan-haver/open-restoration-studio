# MVP release checklist

Baseline 36f1ea661037. The minimum useful release is a single-workstation trip from adding an episode to independently checking a delivered master. Manual editing must work without models. Local AI and automated queues must leave editorial decisions with the operator. See [qualification](qualification.md) for site and human acceptance.

## Findings and work order

| Priority | Observed behavior or missing evidence | Action and acceptance test |
|---|---|---|
| 1 · Subtitle integrity | Review silently merged two cues if the blank separator was missing. Extra blank lines accepted by Projects failed in Review. | Share block parsing and line diagnostics. Exercise numbered, unnumbered, multiline, CRLF, blank-line and malformed input in both paths. Keep their separate timeline rules. |
| 1 · Approval integrity | A completed master with a different recorded file digest could retain the approval badge although handoff would refuse it. | Check the recorded master, file and verification evidence on every read. Recheck the signed input digest at revision load. Compare warm cards, episode and export behavior on changed evidence. Keep original decisions in history. |
| 1 · Intake | A failed source attachment committed an empty episode. Duplicate checking decoded the entire project asset list multiple times per batch. | Commit creation and attachment together for each movie. Build a live digest set once inside the transfer lock. Repeat a failed import and check same-batch duplicates, earlier successes and DVD mapping. |
| 2 · Recovery | A failed initial fetch left the workspace opening indefinitely. A malformed success response could look like a completed action. | Show an accessible retry for failed page reads. Reject unreadable replies. Protect drafts and never replay a write automatically. Verify disconnect and retry in a browser. |
| 2 · Shared disc restore | Four titles from the same image caused four complete reads at restore. | Verify the same inbox path and expected digest once per restore. Continue checking every title, and reject changed bytes or conflicting digests. |
| 2 · Worker health | Work counted as active during shutdown reported zero elapsed time without progress. | Keep measuring stalled work through stopping. Reset after completion. Exercise both transitions. |
| 2 · Release evidence | Local qualification ignored worker and media evidence fields and accepted partial browser evidence. | Validate the proof contents, include them in the receipt, test missing groups and incomplete evidence, and rerun a clean release checkout. |

## Execution and release decision

1. Reproduce on generated fixtures in an isolated workspace. Preserve all original media and production state.
2. Resolve the integrity items first. Test each through the public entry points where possible. Resolve recovery and operational items next.
3. Run the clean checkout suite, then independent duration, additional picture, team recovery and browser checks. Keep a separate record for the tested revision. Repeat qualification on changes.
4. Before distributing a build, verify the packaged application and the published revision match the tested commit. Exercise a clean install on the intended machine. Confirm a real source, listen to the original and dub, inspect faces and captions, and have another person verify the delivery. Record any holds explicitly.

### Installation-dependent checks

- Check local model availability and run assisted and automated work on the target GPU before advertising those providers as validated. The separate generative redraw workflow remains outside the public spatial adapters.
- Test physical recording devices, zoom and assistive technology with the intended operators. A simulated microphone and automated browser checks cover only part of this.
- Qualify container rollout, restore and rollback on the actual target before offering shared hosting. Run the hosted media, monitoring and image checks for the exact revision. Manual workstation use does not require a cluster.
