# NBA data and recovery

## What is available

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
roster, court and history evidence. A validated snapshot can be stale.
Freshness uses final-game dates and validation evidence. Readiness also checks
the active season against due games after a 24-hour allowance.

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
  must be read-only. The local instructions below require no R2 access.
- Local inputs in `data/reference/` include original captures, reports,
  corrections and receipts. Keep the bytes unchanged. Historical source paths
  inside receipts record provenance. The original directory tree is recoverable
  from the [archive](https://github.com/Bet-Zero/nbatools/tree/archive/phase0-20261212).
  Reference files are excluded from Git, generation staging and sync. Never publish
  synthetic fixtures or a provisional development snapshot.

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

Use `python -m tools.daily_update` from the locked environment for individual
isolated operations. Initialize an empty store with `seed STORE --archive ZIP`
or `seed-qualified STORE --source ROOT`. `advance STORE` reads the verified
active receipt, acquires current inputs and compares against that predecessor.
Use `monitor STORE`, `recover-pending STORE` after an interrupted switch and
`restore STORE NEW_DIR` to test the independent backup. Keep the matching
committed code available. The store refuses hosted environments, conflicting
writers, unregistered seeds and changes to protected evidence.

Routine changes are confined to the current regular-season schedule, finals,
paired team and player boxes, their existing derived outputs and validation
evidence. An approved reschedule needs the same unplayed game, teams and venue,
verified replacement tip and retained original schedule. Hold unresolved
postponements, missing games, schema or competition changes and late sources.
The publication check includes daily source identity, original score evidence,
answer hashes, exact changed objects, predecessor and result. Reuse unchanged
objects. A failed post-switch check conditionally restores the last good version.

If the slate changes, stale supplemental evidence is withheld from dependent
answers. To stage replacement context from a verified daily successor, use
`python -m tools.qualify_current_context --renew-from STORE --work NEW_DIR --captures NEW_INPUTS`.
For retained inputs include the approved `--source-pin`. This prepares standings,
game and season ratings and roster for separate review. It cannot activate the
candidate, requalify team turnovers, starter roles or service time, or authorize
a new source. Historical fixes, supplemental qualifications and season changes
require their own controlled review.

## Disabled operations

[Daily jobs](../tools/daily_jobs.py) simulate update and retry at 09:17 and
13:17 Eastern, monitoring at 47 minutes past even UTC hours and a monthly clean
restore on day one at 11:43 UTC. Manual runs use an isolated store. Replay and
actual slot claims are separate. A busy lock is retryable. An interrupted
publication requires inspection. The [monitor](../tools/production_monitor.py)
checks prior manual release evidence separately. Scheduled evidence requires
`--expected-verified-publication --daily-authority FILE --daily-authority-sha256 HASH`
with an independently protected authority and digest. Never accept a candidate's
own claim as its authorization.

Retention is a simulation only. Keep at least the newest four versions, active
and previous manifests, all referenced origins and protected backups. Verify
an independent backup after every switch and a clean restore monthly. Targets
are at most 24 hours of data loss and eight hours to restore service. Keep
production recovery on the existing protected path until a separately approved
handoff. There must be a single active scheduler for each responsibility.

For local acquisition and processing, use an isolated staging directory and
the installed `nbatools-cli pipeline --help`. Never write into an existing
generation. Remote publication, rollback and pruning through this branch's
CLI remain disabled. No deletion is authorized.
