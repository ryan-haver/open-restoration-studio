# Studio rollout plan

The default remains one installation, one writable workspace and a browser. Use Manual without model provisioning. Add only the capabilities an installation needs. Keep source media, recordings, site identities, access settings and operational receipts outside Git.

| Milestone | Implementation | Acceptance | Rollback |
| --- | --- | --- | --- |
| Recording continuity | Save a named edition of Review audio in the existing ledger. Reuse the portable audio format and the same validation for browser and server recovery. | Interrupt a transfer, resume, check content and timing on another browser and restore from a ledger copy. | Keep local originals and portable exports. Retain the upgraded ledger before reverting. |
| Shared work | An optional identity gateway assigns one workspace role per user. Operators edit, independent approvers release and reviewers annotate. | Deny unassigned identities and cross-role operations, check approval attribution, isolate distinct teams in distinct workspaces. | Stop access, preserve decisions and switch back only on an isolated workstation. |
| Operations | Expose queue and storage health using existing application state. Use the existing worker, job leases and hold rules. | Verify counters and health after cancellation and restart. | Keep existing health probes and Activity available. |
| Deployment | Support immutable registry references alongside existing offline images. Provide one command to run candidate checks including Review. | Verify strict source identity, both service profiles and receipt completeness. Require live installation and recovery evidence per site. | Redeploy the previous approved digest with compatible state. |
| Media acceptance | Retain the review gates for picture, translation, voice and release. | Exercise each mode on approved media. Require the full [acceptance plan](enterprise-readiness.md) before shared production. | Hold the affected edition and use its last independently approved predecessor. |

## Scope decisions

Prefer a single independent workspace for each trust boundary. An operator can see that workspace's projects. Separate client organizations need separate workspaces and access policies. Measure queue wait before adding a scheduler or distributed data services. Keep a separate, offline copy of each irreplaceable original. A successful software test alone cannot authorize delivery.

Do not enable a site profile until its responsible operators have rehearsed deployment, device and model behavior, disaster recovery and rollback. Record tested versions, skipped checks, owners and unresolved issues privately.

## Day-to-day use

1. Start [Projects](../README.md) as usual. Solo operation needs no identity service. Manual, AI-assisted and Automated decide how treatments are produced. Every mode retains the delivery review.
2. In Review open the edition and the audio panel. Takes start in this browser. With permission to share the performance, select **Studio audio → Save to Studio** and wait for **Saved and verified**. Repeat after editing. A save includes the takes and their mix and timing settings for this edition. Retry unchanged after interruption to send missing blocks. Only a complete verified save appears in the list.
3. In a separate browser profile open the same edition and choose **Studio audio → Restore version**. Check the cue, selected take, onset, gain and playback. If local work conflicts, export it first and use a clean profile. Keep a portable export and original files separately. For saves over 1 GiB use portable export. The dialog shows the most recent 25 saves for the edition. Older data and unfinished transfers can occupy storage. Budget for the ledger, temporary writes and backup copies. No automatic pruning occurs.
4. Back up embedded Review with Projects or save a standalone [Review ledger](operations.md) with its matching catalog. Test recovery in a fresh workspace. A save on the same disk cannot protect against disk loss. Include browser-only work in the handoff by explicit export or verified save.
5. In Projects check **Activity → Check worker** before starting a batch. Investigate held queues, a down worker, rising wait time and recent failures before retrying. Check free working space after reserve. A local backup age of -1 means no dated local backup was found. Test restores independently of this indicator. Existing monitoring can read Prometheus gauges at `GET /v1/metrics` under the same access policy. No monitoring service is required.

## Optional team pilot

Each workspace serves one trusted group. Every member can read projects and restore saved audio. Use a distinct browser profile per person. Keep one application writer per workspace.

| Role | Additional authority |
| --- | --- |
| viewer | Read and compare |
| reviewer | Write Review notes and save audio |
| editor | Review, edit and run Projects |
| admin | Editor functions, storage administration, backups, note history restoration and shutdown |
| approver | Approve eligible masters independently of production |

The approver must be a different identity from every recorded editor or admin contributor to that episode. Changing roles does not reset the history. An episode needs attributed production activity. Restage and review legacy work before release. Retain earlier history. These controls depend on correct upstream identity and protected storage.

1. Use an existing private gateway with sign-in, TLS and session revocation. Make Studio reachable only from that gateway and trusted probes. Strip incoming `X-Studio-User` and `X-Studio-Gateway` on every request. Inject exactly one of each from verified identity and a server-side secret respectively. Never expose the key to the browser, logs or repository. Disable shared response caching. Allow 1 MiB binary requests plus overhead. Reserve `/healthz` and `/readyz` for probes.
2. Create a private UTF-8 JSON file outside the checkout. Set `gatewayKey` to a freshly generated random string such as the result of Python's `secrets.token_urlsafe(48)`. Set `members` to an object mapping stable, case-sensitive gateway subjects to one lowercase role each. Subjects start with a letter or digit and may contain letters, digits, dots, underscores, hyphens and @, up to 64 ASCII characters. Store the file read-only for the service account.
3. Set `STUDIO_TEAM_FILE` to its absolute path and `STUDIO_ALLOWED_HOSTS` to the gateway hostname. Replace the complete membership file atomically. Both services recheck it on each request. Invalid replacements hold access and readiness until corrected. Revoke sessions at the gateway as well. Already downloaded files require recall. An invalid team file stops startup. An unset variable selects solo operation, so check the deployed setting before opening access. Verify the displayed identity, try an unassigned account, have an editor create a sample, then have a second user approve it. Block access at the gateway during rollback.
4. For Kubernetes, provision a private Secret with the file under `team.json`. Use `python -B tools/release.py render --help`. Pass `--team-secret` and `--team-host` together with the selected role, exact commit, destination and required media inputs. Supply `--image` as the locally inspected registry reference ending in `@sha256:` and 64 lowercase hexadecimal digits. Retain the release receipt separately. Use `tools/release.py check` with the running pod evidence and readiness response. Rehearse a restart, previous-image rollback and isolated state restore before opening access.

## Release decision

Follow [check setup](../CONTRIBUTING.md). Run `python -B tests/check_checkout.py --suite --out ../release-checks` from a clean checkout with a new private destination. Read `checkout.json` for the revision, checks, browser version, recovery and profile evidence. A failure or missing evidence holds the candidate. Rerun on a clean revision after correction.

Before production, have the platform owner record live image and volume checks, gateway identity and revocation, queue interruption and measured restore time and data loss. Have the media leads record full-length picture, subtitle, performance and sync review for each enabled workflow. Include a second playback system, model versions where applicable and the independent decision. Keep incomplete profiles disabled. See [qualification and the joint session](qualification.md) and [alert response and recall](operations-alerts.md). See [acceptance criteria](enterprise-readiness.md).
