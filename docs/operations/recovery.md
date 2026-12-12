# Recovery

How to roll back code or data, restore from backup, and handle an incident.
Every production change here (a deployment, a pointer switch, a credential
change) needs B's approval; reading and checking never does. The longer history
of this manual is in Git (before 2026-12-06).

## Approved recovery objectives

B approved these objectives:

- **Data loss (RPO): at most 24 hours.** The newest backup that can be
  restored independently may be at most 24 hours older than the broken state.
  This needs a backup at least daily while data changes; once the routine data
  lane is on, it backs up after every switch.
- **Recovery time (RTO): 8 hours**, from the first confirmed failed monitor
  check until the site passes readiness and the deployment smoke again. The
  monitor runs every two hours, so report detection time separately.

## Code rollback

1. Find the last good commit and the failing one.
2. Open a normal revert PR for the smallest failing change. Never rewrite
   history, force-push or bypass CI.
3. Merge when CI passes; Vercel deploys `main`. A Vercel instant rollback to
   the previous production deployment is faster, but needs B.
4. Run the deployment smoke ([deployment](deployment.md#monitoring)) and note
   the deployment, commit and generation.

## Immutable data rollback and restore

The pointer keeps the previous generation. Check first, with the read-only key
(no writes):

```bash
nbatools-cli pipeline rollback-generation --target r2 --dry-run \
  --expected-active "$FAILED_GENERATION" --expected-previous "$LAST_GOOD_GENERATION" \
  --expected-manifest "$LAST_GOOD_MANIFEST_SHA256"
```

It checks the pointer, the manifest hash and every file of the target. With
B's approval, run the same command without `--dry-run` using the write key.
It switches the pointer only if nothing changed in between; otherwise it
leaves the pointer alone. If the result is unclear, read the pointer again
before doing anything else. Afterwards check readiness and the questions that
were wrong.

Never point at an incomplete generation, reuse a generation ID for different
content, or write a manifest by hand. If a retained generation is damaged,
restore its exact files from backup first. Keep the failed generation until
the incident is closed.

Locally: `nbatools-cli pipeline rollback-generation --target local`.

## Backups

A backup is a GitHub release named `cloud-backup-<run-id>` holding
`generation.zip` and `backup-receipt.json`. A separate machine without R2 keys
restores each one to prove it works. Protected publication makes one after
every switch. The Monthly Clean Backup Restore workflow also checks the most
recent retained backup on the first of each month at 11:43 UTC. Its run
summary identifies the backup and restored manifest. To restore on any clean
checkout:

```bash
gh release download cloud-backup-<run-id> --repo Bet-Zero/nbatools \
  --pattern generation.zip --pattern backup-receipt.json --dir recovered
python -m tools.cloud_backup recovered/generation.zip \
  recovered/backup-receipt.json recovered/data
```

Never restore over an existing directory. Backups live on the same GitHub
account, so they protect against losing R2, not against losing the account.

`nbatools-cli pipeline recovery-drill --output <file>.json` rehearses publish,
damage, restore and rollback on temporary local data with a simulated bucket. It
touches nothing real.

## Uncertain protected candidate activation

If an `activate_candidate` run fails with
`candidate_activation_started_outcome_unknown`, the switch may or may not have
happened. Don't retry and don't roll back. Keep the run and its artifacts, then
check the pointer read-only with `python -m tools.reconcile_candidate_activation`
(through a targeted real-data run; see its `--help`). It reports one of:

- `base_unchanged`: nothing switched. Find the cause, then start a fresh,
  separately approved activation.
- `exact_candidate_active`: the switch happened. Run the full read-only
  verification, then the backup.
- `conflicting_publication`, or anything unreadable: stop and ask B.

## Credentials lost or leaked

1. Stop publication, rollback and deployment. Never paste credentials into
   tickets, chat, logs or files.
2. Tell B. Rotating, revoking or replacing a key is B's action.
3. Afterwards confirm each key still has only the access it needs (read-only
   for the site and validation), and run the read-only checks first.

## What to record

In the incident's PR or issue: start and end times, the commit, deployment and
generation before and after, request IDs (never raw questions or secrets),
which backup was used, each change made and its result, and the measured
detection time, recovery time and data-loss window.
