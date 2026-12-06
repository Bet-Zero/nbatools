# Finite read-only acquisition pilot evaluation

A three-day pilot can observe source arrival and recovery from an ordinary
source hold without an operator on every run. The current scheduler recorded
41 successful checks across 93 intended slots and a 26h42m07s gap between
observed executions. Missing slots leave service state unknown. A scheduler
observation can bound arrival between the last applicable negative and first
eligible positive. Clock semantics, sustained freshness and production recovery
need independent evidence.

The two qualified NBA clocks were 27h29m54s apart. Four later alternate updates
changed the schedule validator and failed literal NBA clock chronology. The
fourth returned 328 finals while the incumbent remained at 327. The following
green publisher run skipped its update job. Stop before grouped data when the
sources disagree or the NBA clock fails its period and freshness checks.

## Proposed operation

- Use six named UTC slots over at most 72 hours on the existing GitHub runner.
  Choose one early observation and one after the usual incumbent publication
  window for each date. A 06:17 and 13:47 UTC pattern would bracket the held
  late-game and incumbent windows. Set actual dates and times against the
  applicable slate, source expiry and known publication windows. Reserve the
  two body attempts for different advancing slate windows. Allow other slots
  to record metadata when a known source hold would consume a transport attempt.
- Permit one original run attempt per exact slot, a serial concurrency group
  and a hard expiry checked before all provider requests. Store immutable
  slot and body-attempt reservations in Actions artifacts before spending
  their budgets. Treat missing or ambiguous prior reservations as a hold.
  The scheduled job needs only repository content and Actions artifact access.
  Expiry makes future events exit before any provider request. Remove the
  dated schedule under the same finite authorization.
- Check the incumbent pin and alternate publisher workflow metadata. For each
  eligible new signal, keep the unchanged conditional GET and immutable
  identity controls. Check literal source time, final sides and due-game IDs
  before acquiring the grouped team and player originals. Validate status,
  source scope, exact population and bytes using the existing collectors.
  Count partial requests against the cap. Require a new valid source
  signal after a handled clock or coverage hold. An interrupted or ambiguous
  transport remains locked pending diagnosis.
- Record planned time, actual time, skipped jobs, commits, exact validators,
  hashes, first observed eligibility, cutoff, source age and transfer counts.
  Keep scheduler delivery gaps, upstream holds, coherence failures and
  successful runs distinct. Two eligible cohorts can demonstrate limited
  repeatability. Keep the existing 24-hour source freshness requirement,
  24-hour recovery point, eight-hour recovery time and 357/360 monitoring
  objective in the separate production acceptance ledger.

| Ceiling over the pilot | Limit |
| --- | --- |
| Time and attempts | Six named slots, at most two reserved changed-body attempts, 72-hour expiry and 20 minutes per slot. |
| Metadata | 36 upstream HTTP attempts, up to 2 MB per response. |
| Bodies | At most 14 data HTTP attempts and 12 complete originals. The existing two-range transport counts as two attempts. |
| Transfer | 50 total upstream attempts, 142 MB maximum wire bodies including metadata, up to 112 MB decoded source bodies. |
| Account and access | Zero redirects, retries, production writes, new credentials and metered overage. Standard GitHub Actions artifact retention. |

The last successful six-body cohort used 8,949,980 response bytes. The alternate
compressed player log used 741,983 bytes of its 1 MB cap. Confirm included
runner and artifact capacity before enabling the pilot. The 120-minute runner
ceiling and transfer caps are configuration limits. Account for actual Actions
artifact traffic separately. Preserve existing R2 write, backup, retention
and protection policy.

One explicit owner decision can cover the exact dated schedule, the stated
traffic limits, included runner capacity and cleanup. This evaluation carries
zero operating authority. The existing manual changed-source qualification
remains the immediate way to test the next genuine arrival.

[Scheduler and ceiling receipt](pilot-evidence.json) ·
[Fourth conditional observation](../alternate-0438-observation.json) ·
[Original schedule](../alternate-0438-schedule.json.gz) ·
[Skipped update receipt](../alternate-0505-skipped-update.json) ·
[Actual update](https://github.com/llimllib/nba_data/actions/runs/47608949709) ·
[Green workflow with skipped update](https://github.com/llimllib/nba_data/actions/runs/47611335518)
