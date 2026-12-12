# NBA data and recovery

## What is available

The [held backup](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-47599250351)
contains 791 data files. Regular-season and playoff game logs span 1996–97 through
2025–26. Optional datasets have narrower coverage. Older seasons use historical
completion flags. A flag alone does not establish full coverage for an advanced
statistic. See [basketball rules and exceptions](statistics.md).

The backup's 2026–27 regular season has **327 finals through December 4, 2026**.
Team turnovers are explicitly unqualified. An isolated December 10 replay reached
355 games. It is a candidate only. A validated snapshot can be stale.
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
ZIP extracted at the repository root before setup. The pipeline itself needs
no Git history once its inputs are present.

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

## Acquisition and maintenance

Run this pinned replay after the restore. It needs internet access to the public
source archive. Use a new work directory on every run.

```sh
.venv/bin/python -m tools.daily_data_trial \
  --archive "$NBATOOLS_DATA_ROOT/generation.zip" \
  --work "$NBATOOLS_DATA_ROOT/replay" --replay-december-10
```

The trial checks schedule completeness, identities, paired teams and box scores,
builds derived tables, validates a staged generation and reports changed objects.
A missing source or failed validation blocks acceptance. The scheduled trial on
main operates separately. For offline exercises, `make test` replays retained
inputs and `make test-data` rebuilds a playoff slice in temporary storage.

Raw pulls and processing commands use the working directory's `data/` folder.
Run them from an isolated staging directory using the installed CLI. Never write
into a restored generation. Use `nbatools-cli pipeline --help` for maintenance
and local recovery drills. Remote publication, rollback and pruning via this
branch's CLI are disabled. Read-only preflight remains available.

Retain independent backups after each approved switch and verify clean restores
monthly. Recovery targets are at most 24 hours of data loss and eight hours to
restore service. For an incident, preserve the current and previous manifests,
verify the last good backup in isolation and use the approved production recovery
process on main. Confirm generation, readiness and website health afterward.
