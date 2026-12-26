# Operating and recovering a workspace

The local operator can use **Activity → Check worker** without another service. A site using Prometheus can scrape `/v1/metrics` on Projects every minute. Give the scraper its own gateway identity with viewer access and a private route. Label the scrape job `studio`. Give each workspace a distinct instance label. Keep one writer for each workspace and keep probes on a private network.

Install [the rules](../monitoring/studio.rules.yml) in the site's Prometheus configuration. Route by the owner and severity labels. The numbers below are starting points for a single workstation. Review them against measured render times, free space and recovery targets. From `monitoring/` run `promtool check rules studio.rules.yml` and `promtool test rules studio.test.yml` after editing. Test the paging destination with a named operator before relying on it.

## StudioWorkerDown

**Platform** · If the queue process is unhealthy for two minutes, hold new intake. Capture the build ID and last job ID. Check storage and the shutdown hold. Stop normally, confirm the prior writer and its children have exited and restart one instance. Check `/readyz`, review interrupted jobs and confirm the last verified edition before releasing the hold.

## StudioUnreachable

**Platform** · After two minutes, compare private liveness and readiness with the authenticated scrape. Check the gateway, membership file, service logs, mounts and certificate status. Preserve access controls during diagnosis. Restore the last tested configuration and confirm a successful authenticated scrape. Alert separately on a removed scrape target in service discovery.

## StudioQueueDelayed

**Operations** · An unheld queue has waited over 15 minutes for five minutes. Compare active work with the job list and free resources. Resolve any failing prerequisite, resume deliberately and verify the oldest wait falls. Keep the operator's deliberate pause intact.

## StudioWorkerQuiet

**Operations** · An active job has reported no change in progress for over 30 minutes for five minutes. Check the attempt log locally and inspect disk, CPU and GPU utilization. A long model load or encode can be quiet. Confirm the job is stuck before cancelling it through Activity. Wait for its children to exit. Retry against the same approved inputs and verify progress resumes. This alert never terminates work automatically.

## StudioStorageLow

**Storage** · Less than 10 GiB remains after the application reserve for two minutes. Pause intake and check peak scratch requirements before retry. Expand the volume or use the reviewed cache plan. Preserve media, takes and approvals. Confirm enough free space for the job and its backup, then check a small export.

## StudioBackupFailed

**Storage** · A backup failure remains visible for a minute. Keep the last good bundle. Check permissions, source availability, capacity and the matching inbox. Drain writes, create a new uniquely named backup and verify its digest and a fresh restore. A later maintenance action or restart can clear this in-memory indicator. Archive failure events separately.

## StudioBackupDue

**Storage** · No dated local receipt or the latest receipt exceeds 24 hours for five minutes. Check the independent copy first. Take a verified snapshot and transfer it to separate custody. Compare restore time and the latest recovered edit against the agreed limits. The gauge only sees recent local receipts and cannot establish off-site recovery.

## StudioJobFailures

**Operations** · Review failures or interruptions in the last 24 hours. Use Activity for the private diagnostic and trace the affected attempt. Check model availability and consent, retry only after correction and compare the regenerated result. The count decays over 24 hours even when a retry succeeds.

## Evidence and recall

Set `STUDIO_EVENTS=1` for line-oriented JSON events on standard error. Filter by the event field. Join start and finish on the opaque attempt ID in `trace`. Backup events carry their own ID. Keep private service logs separate. Throughput and revocation counts use a rolling 24-hour window. GPU measurements sample the entire first device while providers are configured. The displayed peak is sampled during the current or last job, and -1 means unavailable. A fast allocation between samples may be missed.

An authenticated administrator can periodically copy `GET /v1/audit?after=0` to private independent storage. Each response has at most 200 decisions. Persist the workspace identity, response and cursor together. Continue with `after` set to `next` until `more` is false. Deduplicate by workspace and sequence, retain earlier receipts through restoration and reconcile the cursor before resuming a restored ledger. The feed excludes free text. Older, solo and automatic actions may have no named actor. Use the private episode record to inspect the full decision. Keep the archive access-controlled and immutable under the site's own retention policy.

If a changed edition revokes approval, quarantine downstream copies by the revoked master hash. Have distribution record every recipient, withdrawal and confirmation. Recheck the replacement on two players, obtain an independent approval and associate the replacement digest with the recall. Revoking the Studio link cannot retract an exported file.
