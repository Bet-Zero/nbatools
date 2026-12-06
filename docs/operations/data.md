# Data

Where the site's data comes from, where it lives, how to build it and how it
goes live. This replaces the pipeline runbook, data availability, protected data
publication and product/data workflow manuals; their history is in Git (before
2026-12-06). [AGENTS.md](../../AGENTS.md) holds the standing rules. What each
table contains is in the [data catalog](../reference/data_catalog.md) and
[data contracts](../reference/data_contracts.md).

## Sources

- **1996-97 through 2025-26** (regular season and playoffs) was pulled from the
  NBA's stats site with `nba_api` and is complete in the published data.
- **The current season (2026-27)** comes from the public archive of NBA stats
  captures on GitHub (`sportsdataverse/hoopR-nba-stats-raw`), read by
  `tools/cloud_nba_archive.py` and `tools.cloud_refresh`. GitHub's machines
  can't reach NBA servers directly (the manual **NBA API Reachability**
  workflow re-checks this), so the archive is the cloud route.
- **The acquisition laptop** can collect from NBA servers directly. It is a
  fallback for collection only; development stays in the cloud.

Collecting public NBA data through these routes needs no per-batch approval.
New costs, new credentials, new services or large backfills need B.

## Where it lives

- Cloudflare R2 bucket `nbatools-data`. Each data version is an immutable
  **generation** under `generations/<id>/`, with a manifest of every file's
  size and SHA-256. Unchanged files can be shared with an earlier generation
  instead of copied.
- `metadata/active_generation.json` is the pointer the site reads. It names
  the active generation and keeps the previous one for rollback. It only ever
  switches with a compare-and-swap, so a failed or partial upload leaves the
  last good generation live.
- The site reads R2 with a read-only key. Write keys live only in the protected
  GitHub environment (see [deployment](deployment.md#github-actions-secrets)).
- `GET /freshness` and `GET /readiness` on the site report the active
  generation and its coverage date.

## Building data

The season pipeline pulls raw tables, validates them, builds processed tables
and writes a validation receipt:

```bash
nbatools-cli ops backfill-season --season 2024-25 --season-type "Regular Season"
nbatools-cli ops backfill-range --start-season 2018-19 --end-season 2020-21 --include-playoffs --skip-existing
nbatools-cli pipeline refresh          # the active season
nbatools-cli processing validate-raw --season 2024-25 --season-type "Regular Season"
nbatools-cli ops update-manifest --season 2024-25 --season-type "Regular Season"
nbatools-cli pipeline status --season 2024-25 --season-type "Regular Season"
nbatools-cli ops inventory
nbatools-cli ops show-manifest
```

Before the playoffs start, a season's playoff slice is skipped cleanly.
`--skip-existing` skips a season only when its outputs exist and its validation
receipt still passes. If a season fails partway (usually an NBA timeout or an
empty response), rerun that season, then resume the range with
`--skip-existing`.

Generations:

```bash
nbatools-cli pipeline download-generation   # fetch and verify the active generation into an empty directory
nbatools-cli pipeline changed-files         # what a rebuild changed
nbatools-cli pipeline publish-generation --generation-id <unique-id> --target local
nbatools-cli pipeline rollback-generation --target local
```

`publish-generation --target r2` and `rollback-generation --target r2` change
production. Use them only through the protected publication below or an
approved recovery ([recovery](recovery.md)). Never reuse a generation ID for
different content. `nbatools-cli pipeline recovery-drill` exercises publish,
damage, restore and rollback against temporary local data only.

## Current-season updates

Until the **routine data lane** is on, current-season data stays at its last
published cutoff (December 4, 2026). Don't run the manual protected release for
routine updates. The lane's design, which B turns on once, is linked from the
Resume checkpoint (see [AGENTS.md](../../AGENTS.md)): nightly collect
from the archive, build on the live generation, automatic checks, switch only
if they pass, otherwise keep the last good data and open an issue, then back up.

## New kinds of data: protected publication

A new kind of data, a change to past seasons or a format change goes through
**Protected R2 Data Publication** (`.github/workflows/r2-data-publication.yml`)
and keeps B's approval:

1. Add the data contract to [data contracts](../reference/data_contracts.md):
   source, what a row means, keys, and how missing data behaves.
2. Register a package in `.github/data-publication-packages.json`: the builder
   script, its inputs and their SHA-256, the base generation, the new
   generation ID, and the deployed questions that must answer correctly
   afterwards (`deployed_checks`).
3. Merge it, then run the workflow on `main`:
   - `validate` builds the whole new generation read-only, checks every hash
     against the base and reports the storage it would use;
   - `upload_candidate` uploads it without switching (B approves in the
     `r2-publication` environment);
   - `activate_candidate` switches the pointer (B approves again), verifies
     every file, the site's readiness and every deployed check, then backs up.
   Older packages use the single `publish` mode instead of the last two.
4. Check the new questions on the live site.

If activation fails with an unknown outcome, stop and follow
[recovery](recovery.md#uncertain-protected-candidate-activation). Never rerun
a failed publication run; start a fresh one.

## Missing or wrong data

- If data a question needs isn't published, the answer says so (`no_data` or
  `unsupported`). Never fill gaps with fixtures, old data relabeled as fresh,
  or a nearby season.
- Source disagreements are flagged by automatic checks. Fix what causes a wrong
  answer on the site and log the rest in the
  [known issues](../reference/known_issues.md).
