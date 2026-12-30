# NBA data and recovery

## What is available

Read [live coverage](https://nbatools.vercel.app/freshness) and the
[release checkpoint](development.md#release-decision) first. The rebuilt
site launched with **434 finals through December 21, 2026**, 868 team
rows, 9,552 player lines, 4,340 starts and 501 players. For the latest
statistics, use the [published generation](#read-only-development). The
following counts describe recoverable historical snapshots.

The [held backup](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-47599250351)
contains 791 data files. Regular-season and playoff game logs span 1996–97 through
2025–26. Optional datasets have narrower coverage. Older seasons use historical
completion flags. A flag alone does not establish full coverage for an advanced
statistic. See [basketball rules and exceptions](statistics.md).

The backup's 2026–27 regular season has **327 finals through December 4, 2026**.
Its team turnovers are explicitly unqualified. The isolated product
`clocks-92425ddae92e39a0e060630d` has **355 finals through December 10, 2026**,
710 team rows and 7,844 player rows. It includes game `0022601228` and the later
official corrections. It carries separate turnover, clock, standings, ratings,
roster, court and history evidence. The December 15 [isolated renewal](#start-from-the-complete-product)
advanced that full product to **380 finals through December 14**. All 760
team sides, 8,394 player lines and roles, 3,800 starts, 498 participants and
30 standings and advanced summaries reconciled. The latest roster snapshot
alone lacks service years for eight participants. Earlier official rosters
from the same season fill all eight gaps. The final service table covers all
498 players, including 64 rookies. This renewal adds no new action or period coverage.
A validated snapshot can be stale.
Freshness uses final-game dates and validation evidence. Readiness also checks
the active season against due games after a 24-hour allowance.

### Records within a game

Both snapshots have the same period files. The counts below come from matching
player and team boxes to the final games. An appearance here is one player
with time or a credit in one view. Quarters and halves overlap.

| Competition | Accepted finals | With overtime | Player appearances across all views | Player games with later credit differences |
| --- | ---: | ---: | ---: | ---: |
| 2024–25 regular season | 1,230 | 60 | 138,488 | 8 |
| 2025–26 regular season | 1,230 | 54 | 141,073 | 18 |
| 2025–26 playoffs | 85 | 5 | 9,584 | 28 |

The 84 finals of the 2024–25 playoffs have repeated full-game figures in
the period files. Reject the competition for period questions. No other season
has qualified periods. Individual scorer reports and correction witnesses
cannot provide a complete 2026–27 sample. Later differences affect plus/minus
and, in the 2025–26 regular season, one FGA and some rebound, block and turnover
credits. See [how affected inputs are handled](statistics.md#period-samples).

Both snapshots have five verified starters per side for the four completed
competitions above, including the rejected playoff period files. The first
release added verified starters for 434 current games. Full-game boxes
establish dated player and team IDs. The 30 historical roster files
(13,268 rows) are season snapshots.
The historical directory (1,018 rows) and current service records help
with identity and career questions. None establishes exact transactions,
continuous roster spells or coaching tenures. Inactive lists cover the 2023–24
and 2024–25 regular seasons. Specific absence reasons cover only 18 regular
season games in 2025–26.

The following extra court evidence belongs to the rebuilt snapshot only.
All three games are from the 2025–26 regular season.

| Evidence | Verified scope | What it can establish |
| --- | --- | --- |
| Ordered play-by-play and original NBA actions | `0022500003`, `0022500622`, `0022500726` · 1,750 actions, 536 attempts, 143 assists | Credited clutch actions, attempts, assisted makes and three-point areas. No playoff sample. |
| Matched rotations | First two games · 96 player on/off rows | Minutes and differential. The third game's stint differentials fail reconciliation. |
| Season lineups | 2,594 five-player units at the published 10-minute minimum | Unit minutes and published season rates only. |

Search computes clutch eligibility from the complete ordered timeline,
using the score before each event. On these games 174 events meet the
time and score tests. Of these, 170 have a team credit and 152 a player
credit. They account for 57 points. Neither generation needs a change to
its stored events. The optional processed player and team clutch files
must identify `play_by_play_events.pre_action.v2`. Legacy post-action
totals are rejected and can only be regenerated from trusted events.
The optional `clutch_seconds` field sums the span between the subject’s
first and last qualifying actions separately in each period. It cannot
establish playing time, possession length or time spent within five points.

The 402 substitution actions need an ordered join to verified five-player
intervals, including ties on the clock and checks against scores and minutes.
The separate historical rotation witnesses address participation only.
Whole-game team possession counts support the [covered ratings](statistics.md#capabilities-and-data-coverage).
There is no verified event-level possession boundary, second-chance attribution,
shot-lineup join, defender assignment or tracking feed. Each needs independent
qualification. For example, multiple offensive rebounds on a trip and a
substitution before the basket require explicit possession and lineup rules.

## Storage and source evidence

- Historical acquisition uses NBA Stats through `nba_api`. Cloud acquisition
  reads retained captures from [the public NBA archive](https://github.com/sportsdataverse/hoopR-nba-stats-raw).
  Direct NBA access varies by network. Separate collectors accept official
  schedules, final box score reports and supported supplementary feeds.
- Raw games, team and player box scores are keyed by season and competition.
  `processed/` holds derived features. `metadata/` contains manifests and
  receipts. `qualified_slices/` holds current-season files, evidence and
  metric restrictions. Use the logical readers under `nbatools.data` to find them.
- The existing R2 bucket is `nbatools-data`. Immutable versions live under
  `generations/<id>/`. Unchanged objects can belong to earlier versions.
  Never delete a version based on age alone. The active and previous versions
  are recorded in `metadata/active_generation.json`. Runtime credentials
  must be read-only. Offline rehearsals use independent copies.
- Local inputs in `data/reference/` include original captures, reports,
  corrections and receipts. Keep the bytes unchanged. Historical source paths
  inside receipts record provenance. The original directory tree is recoverable
  from the [archive](https://github.com/Bet-Zero/nbatools/tree/archive/phase0-20261212).
  Reference files are excluded from Git, generation staging and sync. Never publish
  synthetic fixtures or a provisional development snapshot.

## Read-only development

Use the published R2 generation for development and review. After `make setup`
on a trusted checkout, use a dedicated [Object Read only token](https://developers.cloudflare.com/r2/api/tokens/)
scoped to `nbatools-data`. Keep secrets out of source, setup scripts and logs.
Bucket-scoped keys work only with the S3-compatible API. Supply
`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` as protected
direct runtime variables. Allow HTTPS to `<account-id>.r2.cloudflarestorage.com`.
Setup-only secrets and network proxy placeholders cannot sign S3 requests.
Use a trusted environment since processes there can read the key. Leave the
bucket private. The reader checks the destination and stops on redirects.
Lazy reads also support `DATA_SOURCE=r2` with `R2_BUCKET_NAME=nbatools-data`.

In Codex, applying edits to one chat changes only its running machine. Save
the host and variable configuration for future chats in the intended trusted
environment. Each authorized user needs personal secret bindings. Verify the
two reads below in a fresh session before relying on persistence.

Confirm access with two reads, then initialize when real records are needed.

```sh
.venv/bin/python -m tools.published_data --check
make published-data && . .venv/published-data.sh
```

This downloads a private local copy outside the checkout. The first run reads
the pointer twice, the manifest once and each listed file once. It refuses a
mid-download switch. Repeating the command verifies the cache after one pointer
read. For a retained version, use the reviewed ID and manifest SHA-256 together.
A verified cache hit with both pins needs no network access.

```sh
.venv/bin/python -m tools.published_data --pin "$generation" "$manifest" > .venv/published-data.sh &&
  . .venv/published-data.sh
```

Use a new private `--cache` directory if local verification fails. A published
baseline can predate features under review. Check the generation and cutoff.
Keep unpublished changes as separately verified private worker checkpoints
until publication. Never include source captures in a public release or a
website build. The review command has no updater or publication role.

## Restore reference files

A full Git clone already holds the original source bytes. `make setup` runs
`python3 -m tools.restore_references` to read 65 specific files by object ID,
verify their SHA-256 hashes against `data/reference-inputs.tsv` and place them
under the ignored `data/reference/` directory. It never checks out older code,
runs acquisition scripts, rewrites existing files or contacts a remote service.
A shallow checkout needs the original objects from
`git fetch origin tag archive/phase0-20261212` or the owner's retained-inputs
ZIP extracted at the repository root before setup. The full product rebuild
also reads six pinned historical objects from Git in [roster qualification](../tools/qualify_current_roster.py).
Use a full clone with the archive objects for that command.

## Reproduce the held generation

Run from a clean checkout after `make setup`. These commands use a new temporary
directory. The release archive and receipt have separate pinned SHA-256 digests.

```sh
export DATA_SOURCE=local
export NBATOOLS_DATA_ROOT="$(mktemp -d)"
export NBATOOLS_DATA_GENERATION=qualified-current-core-2026-v2-20261205
release=https://github.com/Bet-Zero/nbatools/releases/download/cloud-backup-47599250351
(
  set -e
  cd "$NBATOOLS_DATA_ROOT"
  curl -fsSL "$release/generation.zip" -o generation.zip
  curl -fsSL "$release/backup-receipt.json" -o backup-receipt.json
  echo '1f7a5e31ab7e5676ed257c6cc1ac4793cb83d6d5e634b15f8263ba2aa5deda3b  generation.zip' | sha256sum -c -
  echo '75ee953c5f251ad777e9e9f1b8ecd40099be00ce9d9daf520eed6b3626358e76  backup-receipt.json' | sha256sum -c -
) &&
.venv/bin/python -m tools.cloud_backup "$NBATOOLS_DATA_ROOT/generation.zip" \
  "$NBATOOLS_DATA_ROOT/backup-receipt.json" \
  "$NBATOOLS_DATA_ROOT/data/generations/$NBATOOLS_DATA_GENERATION" &&
make test-data &&
.venv/bin/python -m nbatools.operations.served_coverage
```

The environment root is the **parent** of the data folder. Selecting an immutable
generation is necessary for the qualified current season. A loose directory of
CSVs only exposes historical paths. The restore refuses to overwrite an existing
destination and writes a local `restore-receipt.json`. No active pointer changes.

Reuse this root, its ZIP and its receipt throughout development. Reselect the
generation with the same variables in a new shell. Do not redownload it for a
new worktree.

## Rebuild the candidate

Use a clean committed checkout and an absolute scratch directory with several
GB free. Each output directory must be new. The first run uses bounded public
archive reads and the original Git inputs. It never writes to a remote service.
Keep the inputs and result outside the checkout.

```sh
export DATA_SOURCE=local
held="$NBATOOLS_DATA_ROOT"
work="$(mktemp -d)"
.venv/bin/python -m tools.rebuild_candidate --archive "$held/generation.zip" \
  --work "$work/product" --full
```

For an offline rebuild, supply `--retained "$work/product/inputs"` to the same
command with a new destination. It verifies the retained source fingerprints.
The [rebuild](../tools/rebuild_candidate.py) replays the recurring core and
qualifies each additional layer against its exact predecessor. The index for
the 60 completed competitions must reproduce the original columns, types and
row order. The historical clock supplement verifies a fixed set of 40 games
with inconsistent durations. No routine job can amend history.

Confirm `state=verified` in `product/result.json`. The final local layer has
990 files and manifest SHA-256
`996d0ed1d26d5679d846027554738e82ac43601c7a21d0f07e3d39425991ca21`.
Select it for [search and testing](development.md).

```sh
export NBATOOLS_DATA_ROOT="$work/product/clocks"
export NBATOOLS_DATA_GENERATION=clocks-92425ddae92e39a0e060630d
make test-data
```

## Rehearse updates and recovery

```sh
.venv/bin/python -m tools.rehearse_daily --archive "$held/generation.zip" \
  --work "$work/rehearsal" --retained "$work/product/inputs/daily" \
  --qualified "$work/product/clocks"
```

When using an existing input directory, reference its `daily/` child instead.
The [rehearsal](../tools/rehearse_daily.py) starts at 327 games, adds 15 and
then 13 from consecutive source revisions, then checks a correction at 355.
It evaluates the official schedule at each recorded time. It checks changed
and stable answers, no-op updates, failure before and after switching, competing
predecessors, an independent restore and simulated retention. The result records
the code revision, exact manifests and answers. Simulations and archive replays
cannot establish production freshness. The original fixed-archive
[trial](../tools/daily_data_trial.py) remains available separately.

### Start from the complete product

Run from a clean, committed checkout. Use the `held` and `work` variables
above and the actual inputs directory if you supplied `--retained`. Each
path below is private. Keep the protected directory separate from the worker
and outside the repository. No R2 or Vercel credentials are needed.

```sh
umask 077
export DATA_SOURCE=local
unset NBATOOLS_DATA_ROOT NBATOOLS_DATA_GENERATION
inputs="$work/product/inputs"
.venv/bin/python -m tools.daily_update seed-qualified "$work/initial" \
  --source "$work/product/clocks" --inputs "$inputs"
.venv/bin/python -m tools.daily_worker initialize "$work/initial" "$work/private"
.venv/bin/python -m tools.daily_worker update "$work/today" "$work/private"
.venv/bin/python -m tools.daily_worker monitor "$work/today" "$work/private"
.venv/bin/python -m tools.daily_worker restore "$work/today" "$work/private"
.venv/bin/python -m tools.daily_jobs retention "$work/today"
```

A new worker directory restores the last verified backup before claiming a
due slot. Use the same protected directory across runs. Early calls can
return `not_due`. Duplicate claims return their recorded result. For an
immediate check without scheduler enrollment, use `tools.daily_update advance
STORE` on a separate seed. Never advance an enrolled store behind the worker.

The updater checks the official schedule, team and player logs, 30 team rosters,
standings, player directory and bios, game and season advanced inputs, inclusive
team turnovers and the reconciliation box at a single archive revision.
Reuse the 37 verified supplemental inputs from the rebuild by content hash.
Read Traditional boxes for new games, corrections and revised starter evidence.
The first live advance from the pinned 355-game slice may reuse up to 59
additional cached boxes from the December 19 archive. Check their contents
against both revisions at acquisition and restore. No replay or subsequent daily
update receives that initial allowance. A delayed live update can carry completed
downloads across private retries. Recheck each prior run, path, size and blob
against the current directory before using it. Changed bodies consume the
normal allowance. Never publish a partial slate.
A roster or role change can matter on a day with no new finals. Validate
identities, paired scores, five starters per side, rookie eligibility,
possessions, rankings and turnover credits against the same game population.
Keep rebounds from the paired final boxes. Beyond the original Chicago check,
a one-rebound shortfall in the Base turnover feed requires the same missing
defensive rebound in one player's log, confirmed by that revision's Traditional
box, the team total and the corrected player sum. Retain the original box and
bind its digest and both credits to the turnover proof.

Use paired final scores for margins. [Reconciliation](../tools/daily_reconciliation.py)
checks individual credits, minutes and margins against Traditional boxes even
when team totals balance. For later revisions, require a unique change across
both team products or a verified player season residual. Ambiguous offsets need
game-level evidence. Rounded clocks cannot settle a disputed substitution.
At neutral sites use the verified schedule and box designation for identity
only. Neither club gets physical home credit. For departed players, recheck
same-season roster originals and search pinned history on a bounded cursor.

Investigate at most two new or materially revised games per attempt. Carry
verified progress in the private retry. Counts require exact
scorer, box and period credits. Check affected lineups against rotation stints.
An incomplete clock needs a unique solution tied to recorded stoppages. NBA
and ESPN plays can share identifiers. Never count them as independent votes.
Check possession changes from events before correcting pace. Missing or
contradictory evidence holds the entire update.

Check retained originals against pinned directory entries. Reuse intact
proofs outside the new-case limit and revalidate season dependencies. A missing
member can be restored only at its pinned revision and digest. Changed bytes
fail verification. Keep earlier evidence and record an explicit supersession
when a later official correction qualifies.
Record settled, reopened, confirmed or superseded cases in the slice.
Full corrections remain in the turnover proof. API consumers should disclose
the game, state, affected fields and inferred clock basis from
`recovery.games[game_id].provenance`. Keep provider captures private.
An [offline code migration](../tools/daily_migration.py) requires separate
approval of both commits, the predecessor inventory and the resulting lineage.
For each release preserve the earlier lineage, original checkout, vault and
rollback generation. A migrated worker requires a separately reviewed scheduler
pinning both `REVIEWED_CODE` and `APPROVED_LINEAGE_SHA256`. Verify that the
private copy of `lineage.json` matches this independent approval before use.
Follow [the installation procedure](#install-a-reviewed-worker-migration).
Unchanged inputs produce no publication.

In the daily update report, `renewal.context.unknown_service_years`
measures gaps before the roster supplement. The roster step requires a
single verified value per participant and rejects conflicting sources.
The [coverage check](../tests/engine/test_basketball_context.py) compares
the final answers against the service table.

In project Actions, the daily updater uses the job's
read-only token for pinned GitHub metadata and recovery contents requests.
This avoids the shared anonymous quota. Raw files and local runs still use
public reads. A denied request stops the run without switching credentials.
A pinned daily archive read that fails with HTTP 403, HTTP 404 or a TLS
error waits for a later scheduled slot. Each attempt still requires a secure
connection, a direct response and the pinned size and Git blob. Repeated
failures need provider or access diagnosis. Keep the ledger and TLS checks intact.

Per acquisition, allow at most 64 requests, 32 MB and 600 seconds including
metadata and ranged reads. A transient read may retry once within those caps.
Defer rate limits to the next slot. The next slot can reuse verified work after a
transient failure. Preserve integrity failures for investigation. If games are
overdue or required sources disagree, keep the last verified generation.
A reschedule needs the same unplayed game, teams, venue, previous schedule and
a verified new tip. Keep new schemas, competitions, seasons and historical
changes outside routine updates. Optional evidence still has its own limits.

In [issue #854](https://github.com/Bet-Zero/nbatools/issues/854), the earlier
trial on the old site encountered a metadata rate limit. At the December 14
retry (07:59 UTC) the [then-current archive](https://github.com/sportsdataverse/hoopR-nba-stats-raw/commit/7365b2ee1b6f278996025f9671c340c83abbf5f8)
still listed games `0022600349`–`0022600354` as scheduled. The rebuilt
slate check also stopped there. The [next day's data](https://github.com/sportsdataverse/hoopR-nba-stats-raw/commit/e1a21528a221e0e40a96fef284642f1b87bd1e55)
resolved all six with 12 team lines and 129 player lines. The retry ran
before the rebuilt worker's first slot. Never infer schedule delivery from
the cron expression. Check actual dispatch times and monitor missed slots.

On December 15 the rebuilt check first refused all 11 missing December 14
finals. The [13:14 UTC revision](https://github.com/sportsdataverse/hoopR-nba-stats-raw/commit/bf50c886fe0c1ce8436aebacb8b5c587d31d84f0)
then supplied the complete slate. The first live advance from the 355-game
seed used 48 requests and 10,650,056 bytes. The repeat used 22 requests and
212,729 bytes, with zero changes. The [release check](development.md#release-decision)
uses the full held-to-candidate difference. The 23 objects and 5,993,904
bytes relative to the private seed alone would omit required evidence.

In the first next-day revisions for October 20–December 19, 2026,
[schedule](https://github.com/sportsdataverse/hoopR-nba-stats-raw/commits/main/nba_stats/json/scheduleleaguev2/2027.json),
team, player and advanced game logs changed together for 56 of 57 game dates.
The 56 original league game finder files had both sides of all 411 due games.
Those commits ranged from 08:08:52 to 08:20:15 Eastern (median 08:13:26).
The three October 29 games appeared in the [October 31 catch-up](https://github.com/sportsdataverse/hoopR-nba-stats-raw/commit/182f6e1538a783720609cc6b96635425e9be311e).
Commit times measure mirror availability. They cannot guarantee every supplement,
statistical reconciliation or scheduler dispatch. Keep the two slots and catch up
all outstanding games after a missed day. The 24-hour service grace from tip
is distinct from the prior-date requirement and the preview schedule age limit.

### Verify the first release

```sh
.venv/bin/python -m tools.preview_storage --held "$held" --candidate "$work/product/clocks"
# After a real isolated update has advanced the complete product
.venv/bin/python -m tools.preview_storage --held "$held" --candidate "$work/today" \
  --prepare "$work/first-release"
```

The first command replays the frozen preview at its recorded time. The second
requires a current live source and an unbroken chain back to that qualification.
It restores the new independent backup, checks the exact object layout against
the held release and compares native HTTP answers. Both use an in-memory bucket.
The resulting `qualification.json` cannot authorize itself. Keep the restored
tree, private archive and approval components outside the checkout. Follow the
[protected release procedure](development.md#release-decision) for first
activation. The scheduler derives its first baseline from the approved
[release decision](https://github.com/Bet-Zero/nbatools/actions/runs/51071847604),
deployed generation, manifest and publication timestamp.
The superseded preview staging workflow is archived. Never rerun it.

Run on the exact worker commit that prepared the candidate. Preparation and
staging stop if the schedule exceeds 24 hours or an earlier Detroit game
date has an unfinished game, even during a batch. The public monitor can
still be green during its per-game grace period. Repeat the time and slate
checks immediately before deployment.

The iterator checks the latest due games, held pointer, manifest, bucket
budget and existing object bodies. It yields one create-only stream at a
time for missing physical keys, with the exact candidate manifest last.
Exhaust it for final verification. Any interruption, conflict or changed
pointer stops the attempt. Leave existing objects alone. Recheck the
authority, freshness and allowance before retrying. This does not register
a release, activate a generation or confer permission to stage it.

### Protected recovery and staging

Use the private Standard bucket `nbatools-worker-recovery` only for worker state.
The website and development reader stay on `nbatools-data`. Use separate recovery
**Object Read only** and **Object Read & Write** principals scoped to the recovery
bucket. The latter also permits deletion at Cloudflare. Keep it in the protected
backup process only. The [initial writer](../tools/preview_backup.py) allows
one bounded inventory, reads of approved objects and create-if-absent writes.
It rejects pointer changes, other buckets, overwrites and deletes. These controls
and the 250 MB pair / 400 MB combined ceilings are application limits.

To reproduce the first production backup, use the release worker at
`8a4b2032`. Put the backup helper checkout **last** on `PYTHONPATH` so
`tools.daily_store` resolves to the original worker. In a protected process
call `preview_backup.preserve(config, seed, historical, release=release,
approved=approved, check_capacity=check_capacity)`. Each initial argument is
`(absolute_archive_path, independent_sha256)` for the 355-game seed at `2c444181` then the
414-game history at `e25123b7`. Use a bucket-only R2Config and a callback
that confirms fresh shared headroom before the first request. Never print
keys, raw exceptions or component digests.

For a new current release set `release=(archive, prepared, pins)`. Bind
`pins` to `worker` and `qualification` SHA-256 digests and exact
`max_bytes` and `max_creates` from the rehearsal. The approved value is
`daily_store.sha(daily_store.encode(index))`. The index maps `seed` and
`historical` to the independent archive digests and `release` to
`daily_store.sha(preview_stage.decision(**pins))`. Omit the last field
when preserving just the initial pair. The index is written last. Keep its
digest separately protected. Only the complete aggregate goes into the
[manual dispatch](development.md#release-decision).

For the initial three workers, take the aggregate digest from the title of
[run 50942029678](https://github.com/Bet-Zero/nbatools/actions/runs/50942029678)
on `7930b22b`. A protected replacement runner uses just the recovery reader.
Parse the verified JSON from `worker_recovery.Recovery(reader).fetch(approved)`.
Fetch its `release` decision the same way and verify its `qualification` object.
Use the release worker's reader to fetch the archive by its digest with
`fetch(pin, MAX_CHECKPOINT)`. Use the index's `seed` or `historical` digest,
or the decision's `worker` digest for 424 games. In the matching original
checkout, run `python -m tools.restore_references`, then
`python -m tools.daily_handoff resume NEW_STORE PRIVATE.zip --sha256 HASH`
with the verified private archive and that digest.
The [434-game release](https://github.com/Bet-Zero/nbatools/actions/runs/51071847604)
uses the same recovery format. Expiry blocks staging but permits restoring
a worker to collect new live evidence. Check the exact
generation and answers before releasing any earlier copy.

## Daily operation

[Open daily maintenance](https://github.com/Bet-Zero/nbatools/actions/workflows/daily-core-refresh.yml)
or read the [production checkpoint](development.md#release-decision).
GitHub starts a clean public Ubuntu runner. The
[installed workflow](../.github/workflows/daily-core-refresh.yml) checks
out the registered updater revision even when main has advanced. Each
job verifies the exact definition and environment rules. A data update
does not deploy code. The old trial, monitor and monthly job stay retired.

| Responsibility | Clock | Normal result |
| --- | --- | --- |
| Acquire and qualify | 09:17 America/New_York | Check all outstanding games and corrections at one source revision. Back up, publish changes and compare live answers. |
| Retry | 13:17 America/New_York | Skip acquisition after a successful morning claim. Otherwise recover and try again. |
| Monitor | Every even UTC hour at :47 | Compare public identity, health, readiness, cutoff and four answers. Check backup availability and missed runs. |
| Recover | First day of each month at 11:43 UTC | Use the private reader to restore the worker and a second clean serving tree, then compare the website. |

GitHub applies U.S. daylight saving changes to the Eastern slots. Delivery
can be late. The next successful update catches up all due games. A monitor
checks for a missing update after a 90-minute grace period following the
retry. It also checks the previous monitor and monthly delivery.

**Owner controls.** In [Actions](https://github.com/Bet-Zero/nbatools/actions/workflows/daily-core-refresh.yml),
**Run workflow → main → verify** repeats an independent read-only recovery.
**Initialize** is for first enrollment only. Never rerun an old job or
manually advance an enrolled worker. Disable this workflow in Actions
to pause publishing during an incident. That also pauses its checks.
Use a fresh verification after recovery and confirm the next scheduled run.

**Trust boundary.** Keep the `nbatools-daily` environment restricted to the
single branch `main` with no routine approval. The `r2-publication` environment
stays separate with owner review. The account ID and Account Analytics Read
token supply usage. The data publisher (`DAILY`), private writer
(`RECOVERY`) and private reader (`BACKUP`) have different bucket-scoped
keys. Only a scheduled update gets both writers. The website and normal
development use only their respective data readers. All publication jobs
share `r2-data-publication` concurrency. Never give a PR access to these keys.

**Investigate a failure.** In [GitHub notifications](https://github.com/settings/notifications)
enable Actions failures for the scheduled actor. Follow the run summary,
[website status](https://nbatools.vercel.app/freshness) and
[readiness](https://nbatools.vercel.app/readiness). An ordinary morning
source delay keeps the last release and waits for the afternoon retry.
A failed retry, failed live verification, backup problem, unexpected identity
or resource warning needs attention. Check the latest successful cutoff
and any missing games. Respect integrity holds. Never edit claims to force
a run. Disable daily maintenance in Actions if a release is unsafe. A stopped
GitHub scheduler cannot report its own outage. Check provider notices about
inactive public repositories and confirm real delivery after re-enabling.

**Persistent statistical contradiction.** Keep the last verified generation
and disclose the cutoff and outstanding games. Trace affected IDs and fields
in the private receipt to pinned observations, scorer evidence and season
totals. Correlated official products can share a wrong observation. Preserve
each revision and correction. If the next complete capture still conflicts,
escalate with sanitized IDs and reasons. Seek authoritative evidence or a
separately reviewed general fix. Requalify the entire slate. Never edit
claims, invent credits or force publication.

**Recovery.** The private `worker/current.json` points to a checksum-bound
index. Keep the complete predecessor chain, including receipt and journal
objects. Each update restores to a fresh directory. The worker saves slot
claims and verified recovery bytes before changing the active pointer.
It reuses unchanged data, verifies every predecessor and candidate body
and switches with the exact prior ETag. A bad live check restores only
its own pending version. A fresh protected worker reconciles interruptions
and recognizes a lost response after a completed switch. A competing pointer
or corrupt evidence stops publication. Never force a write or remove objects.
For earlier versions, follow the immutable index's `previous` link, verify
the expected generation and restore to a new directory with
`Recovery.restore(index_digest, new_vault)`. Use the registered checkout and
the complete vault, not just its ZIP. The worker archive includes private
source evidence. Keep it out of GitHub artifacts, Vercel, logs and public storage.

**Capacity.** The first 434-game archive used 93.73 MB. A reconstruction
from reusable parts reproduced it byte for byte. It shares 89.22 MB of
compressed history with earlier snapshots. The last daily change required
6.71 MB in statistical files and a manifest plus 4.54 MB in checkpoint
parts before journal records. Keep all generations and source evidence.
No automated pruning is enabled.

The December 22 estimate covers the 796 remaining games over 103 game dates
through April 11. Scaling all current files and the changing backup parts
with game count, plus 1.21 MB per change for operational records, gives
0.45–0.46 GB in 30 days and 2.35–2.54 GB through the regular season. The
higher estimate allows a change every calendar day. Check headroom again
before postseason expansion, a new season or material growth in other
projects. A new season needs its own approved data qualification.

The [storage guard](../tools/operations_storage.py) reads account-wide
Cloudflare analytics. It warns at 7.8 GB, 750,000 Class A or 7 million
Class B operations. It reserves 300 MB, 20,000 A and 350,000 B beneath
local ceilings of 9 GB, 900,000 A and 9 million B. Missing or old usage
readings stop the job. These software thresholds cannot limit a provider
bill. Recheck other projects and [R2 pricing](https://developers.cloudflare.com/r2/pricing/)
before changes. Use standard public Ubuntu runners and no persistent
Actions artifacts. After the first independent updater migration, allow
nine normal website requests per monitor (108 per day), plus publication
checks, monthly verification and bounded retries. Each website approval
adds one GitHub Actions read. A missing record or exhausted quota stops
approval. No new permissions or workflow edits are needed.

**Protect the live CI record.** Never rerun a past Foundation job on main,
even to debug an unrelated problem. The updater checks the Foundation
push with the highest run ID for each SHA. Rerunning it can block the live
website's next approval while the run is pending or if it fails. Preserve
the last verified data and follow the
[missing CI procedure](development.md#approval-permissions-and-missing-ci).

### Updater only

Keep the website and generation in place. Read the
[approval and evidence policy](development.md#approval-permissions-and-missing-ci)
and [compatibility rules](development.md#compatibility-changes).
Use a clean full-history checkout of the proposed main merge carrying the
exact installed predecessor registration. Run the release checks and use
the independent verdict's full PR head for `reviewed`. With existing operator
access, run

```sh
git fetch origin main
git fetch origin "refs/pull/$pr/head"
.venv/bin/python -m tools.website_release "$(git rev-parse HEAD)" --reviewed "$reviewed" --updater
```

This verifies the merged updater, main protection, Foundation on the updater
and live website, compatibility and a quiet window. Confirm the live generation,
manifest, cutoff, known answers, capacity and rollback options independently.
The command cannot install, approve a private checkpoint or pause operations.
Keep the eligibility check separate from the installer, which must remain
usable for recovery during a provider outage. Never give the daily job
the operator's token. For a website-only change leave the worker untouched.
Before adding a required review or a second required check to the main
ruleset, qualify and migrate an updater that can enforce the new policy.
Changing the ruleset first blocks this preflight.

**Rehearsal.** `make test` runs the [scheduled publication drill](../tests/integration/test_scheduled_publication.py)
with a miniature generation and two in-memory buckets. It covers real
conditional writes, failed live checks, a cold runner after either pointer
write and the afternoon retry. It needs no private access.
`make test-data` uses a restored generation, synthetic
lineage and an in-memory private store. Allow time and temporary disk for
several full restores. To qualify the actual predecessor before installation,
obtain separate authorization for an independently restored full vault
and its independently reviewed inventory digest. In an isolated local
session on the protected host use a private absolute path outside Git, a
disposable copy, the proposed checkout and no cloud credentials.

```sh
env -i HOME="$HOME" PATH="$PATH" DATA_SOURCE=local \
  .venv/bin/python -m tests.integration.test_release_rehearsal \
  "$restored_copy" --inventory "$reviewed_digest"
```

Require `ready`, `installed`, independent recovery and byte-identical rollback.
The rehearsal writes temporary files and an in-memory store only. It cannot
replace independent review of the fresh production migration digest.

**During operation.** The updater SHA still identifies the claims, receipts
and private lineage. Approval pins one website before source acquisition.
The first observed generation and manifest must match the protected
snapshot even if a later status response would have matched it.
On a changed generation the updater checks the old snapshot before staging
and the candidate through the pending switch. It checks the same website
again after the last answer, including on unchanged days, monitoring and
recovery. The private update outcome and monitor identify the website
separately. The receipt format stays unchanged.

A failed pending check triggers conditional recovery. A lost acknowledgement
can already represent a completed publication. The protected runner still
needs normal GitHub event and environment authorization. Once admitted, it
reconciles pending state from the journal and pointer before approving any
new acquisition, without querying the website or its Foundation run.
Independent restoration still checks local bytes if website approval
fails, but cannot report live success.
No cross-provider lock exists. Investigate every unexpected alias change,
check the pointer and private head and wait for the next scheduled slot.
Never override a stale claim or adopt another website during a run.

### Install a reviewed worker migration

After the 13:17 New York slot has finished and outside the release exclusion
windows, have the owner pause maintenance under separate authorization.
Drain queued and running publication, monitoring and recovery jobs. Freeze
deployments and competing changes. Record the installed scheduler, application,
verified pointer, rollback generation and worker checkout. Resolve pending
transactions first. Repeat the [operator preflight](#updater-only).

On a protected host use the clean reviewed successor commit containing the
exact predecessor scheduler. Set `DATA_SOURCE=local` and choose an absolute
new private directory outside Git as `$work`. Use the approved account and
usage reader. Check free capacity. Supply only the indicated private bucket
role per process. Keep both vaults, approvals and output private.

1. With the BACKUP reader run
   `.venv/bin/python -m tools.daily_install prepare "$work"`. This captures a fresh
   checkpoint and prepares a separate copy locally. Compare `source`,
   `output` and `review.json` with the installed registration and served
   generation. Independently review both commits, account binding, index,
   ETag, inventories, receipts, claims, retry archive and lineage. Obtain
   the approved review SHA-256 independently as `$approval`.
2. With BACKUP run
   `.venv/bin/python -m tools.daily_install check "$work" --approval "$approval"`.
   Require `ready`. Immediately before installation repeat the operator
   preflight and match the alias, generation and manifest to the frozen
   record and `source/verified.json`. Stop if anything moved. With RECOVERY run
   `.venv/bin/python -m tools.daily_install install "$work" --approval "$approval"`.
   It verifies immutable parts, switches only against the reviewed ETag
   and restores from storage. Repeat the reader check and require `installed`.
3. While paused keep the verified compatible website in place. For the
   first transition it must still be `e1aee1a1f03a52a462ee367bae4a2e8894854862`.
   In a separate registration PR change **only** the two workflow values
   `REVIEWED_CODE` and `APPROVED_LINEAGE_SHA256` to `current` and `lineage`
   from `review.json`. Require independent review, exact template rendering,
   owner merge approval and successful Foundation CI on main. Recheck the
   alias, generation, manifest, answers and rollback readiness. Have the
   owner enable maintenance and run **verify** on main. Require a clean
   restore, the next monitor naming the expected website SHA and the next
   successful scheduled update before any website deployment.
4. On failure keep maintenance paused. If it has resumed, have the owner
   disable it again and drain queued and running jobs. Check the private
   head, slot claims and journal. Resolve any pending transaction through
   authorized recovery before attempting reversal. After a lost response
   run the reader check first. Retry the identical approved operation only
   against its unchanged source.
   Before the first update slot and only while the migrated head is
   unchanged, an authorized reversal uses RECOVERY with
   `.venv/bin/python -m tools.daily_install rollback "$work" --approval "$approval"`.
   Require `rolled back` from the reader check. Restore the exact prior
   scheduler and lineage under separate approval by reverting the registration
   PR if it landed. Verify the prior updater supports the current website.
   If returning to the legacy updater, restore
   the exact legacy website before resuming. Confirm the live pair, cutoff,
   answers and independent recovery. Rollback links a new index to
   the installed one. After a slot or changed claim use a newly reviewed
   forward migration. Never reuse the earlier approval.
   Never force a replacement or rerun initialization.
