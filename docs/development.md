# Development and release

Use Python 3.12, uv, Make and the Node version in `.nvmrc`. Run commands from
the repository root. `make setup` installs locked dependencies into `.venv`
and `frontend/node_modules`. Never commit local environments or data outputs.

| Command | What it verifies |
| --- | --- |
| `make check` | Python lint and formatting, frontend lint |
| `make test` | Offline source replay, data integrity, independent calculations, HTTP protections and integration |
| `make test-data` | Historical coverage, real answers, source consistency and temporary rebuilds using a [restored generation](data.md) |
| `make test-web` | React behavior including drafts, error states and result layouts with isolated inputs |
| `make build` | TypeScript and the production frontend bundle |

For a focused check run `.venv/bin/python -m pytest tests/statistics` or
`npm --prefix frontend test -- src/test/resultRenderer`. Keep real source
checks marked `needs_data`. Use controlled rows for calculations and
small independent source extracts for known answers. Keep pure
interpretation tests in `tests/interpretation/` free of NBA files and network
access. Integration tests may use an isolated restored generation.

Run `.venv/bin/nbatools-cli --help` for data operations. After building the
website, run `.venv/bin/nbatools-api` for the local website and API. For
frontend development, use `npm --prefix frontend run dev` alongside the API.
With a selected generation, the CLI accepts JSON directly or on stdin.

```sh
echo '{"season":"2025-26","season_type":"Regular Season","steps":[{"wl":"W"},{"stat":"ast","min_value":5}],"metric":"pts","calculation":"average","rank":"desc","minimum":10}' | .venv/bin/nbatools-cli structured-query -
```

The equivalent English request is
`.venv/bin/nbatools-cli query "Who averaged the most points in wins with at least five assists in 2025–26, minimum 10 such games?"`.

Pipe the same JSON into `.venv/bin/python -m tools.measure_search` for local cold
and warm response time, file opens, peak RSS and uncompressed response bytes.

## Player-game checks

Run the offline examples and negative controls with
`.venv/bin/python -m pytest -q tests/engine tests/statistics`.
After [restoring the pinned generation](data.md#reproduce-the-held-generation),
keep the three exported variables in the same shell and run both commands.

```sh
.venv/bin/python -m tools.player_game_examples
.venv/bin/python -m pytest -q -m needs_data -s tests/engine
```

The [independent check](../tests/engine/test_real_games.py) derives winners from
final scores and orders exact fractions from raw player rows.
[Additional combinations](../tests/engine/test_combinations.py) check game IDs,
window order, group limits and ties. Test supported and missing sources on the
[held and rebuilt generations](data.md). Compare the two HTTP adapters and
both inputs. In Chromium at 375 and 1366 px, verify answers, keyboard and touch,
paging, log inspection, edits, saved questions, reopened links, export scope,
zero matches, ambiguity, timeout and stale-response recovery.

To repeat the larger milestone checks without a data generation, run
`.venv/bin/python tests/engine/test_milestone_histories.py 2100 900`.
The two seeds cover 2,100 scoring and rebound trials and 900 shooting
trials. Each uses every resolution of the disputed appearances in that
fixture. Check the displayed values, IDs, rank, cutoff and later stages
against the independently enumerated histories.

### Reproduce the action sample offline

Start with the [held generation](data.md#reproduce-the-held-generation). The
[three-game extract](../tests/fixtures/verified/actions) retains 17 source
fields and all 1,750 records from the public Apache 2.0 archive. It omits
play descriptions and names. Resolve identities from the held final boxes.
The following commands create a separate local review generation in a new
directory. Allow about 410 MiB for the local copy. No network, credentials,
active pointer or other rebuild inputs are needed.

```sh
.venv/bin/python -m pytest -q tests/integration/test_review_actions.py
base="$NBATOOLS_DATA_ROOT/data/generations/$NBATOOLS_DATA_GENERATION"
work="$(mktemp -d)/actions"
generation=$(.venv/bin/python -m tools.review_actions --base "$base" --work "$work") || exit 1
(
  export DATA_SOURCE=local NBATOOLS_DATA_ROOT="$work" NBATOOLS_DATA_GENERATION="$generation"
  .venv/bin/python -m pytest -q -m needs_data tests/engine/test_action_studies.py \
    tests/engine/test_court.py::test_clutch_actors_and_before_action_margin
  .venv/bin/nbatools-cli query "Top 5 players by assisted corner threes by shooter and passer in games 0022500003 0022500622 and 0022500726"
)
```

The tool checks the held manifest and source hashes, replays the existing
normalizer, checks both sides and player credits and validates the new tree.
To verify all three projections against an independently obtained pinned
archive, add `--archive /path/to/cdnnba_2025.tar.xz` when creating a fresh
review directory. The [source notice](../tests/fixtures/verified/actions/NOTICE)
and [per-game pins](../tools/review_actions.py) identify the upstream bytes.
Without that archive all three games can be checked against their pins
and the final boxes, but the upstream extraction cannot be independently
repeated. This layer exercises actions, shots and assists only. The clocks
candidate includes additional evidence and has its own manifest.

## Performance and costs

Measure in fresh processes after a change to readers, selection, ranking or
serialization. Include the opening leaderboard, a multi-season participation
filter and a career. Use `tools.measure_search` with the same JSON the client
sends. The first call includes application imports. The second reuses process
caches. File opens include verification. Local timings cannot establish network
or platform latency.

To repeat the largest regular-season period checks, select a restored local
generation, then run each command from the repository root.

```sh
for scope in quarters halves; do
  .venv/bin/python tests/engine/period_scaling.py "$scope" | .venv/bin/python -m tools.measure_search
done
for copies in 1 2 3 4; do
  .venv/bin/python tests/engine/period_scaling.py "$copies"
done
```

The first loop uses both real seasons. The second substitutes disjoint copies
of the verified 2025–26 regular season in memory and scales the attempt floor.
Compare the normalized leaderboard hashes for one through three copies. The
fourth must stop at the 300,000-record limit. This tests expansion, memory and
ranking on controlled inputs. It cannot measure remote reads or certify other
seasons.

The query functions have 1,024 MiB and 20 seconds. The native handler allows
17 seconds including a 0.5-second response reserve. Keep serialized replies
below the [platform limit](https://vercel.com/docs/functions/limitations) and
measure actual hosted cold and warm queries before switching. Confirm the
account's remaining function, build and bandwidth allowances. Local checks
cannot verify billing headroom.

The retained measurements use local files through December 10.
The opening English question, participation filter and career query took
1.15/0.08, 1.25/0.43 and 2.29/1.67 seconds cold/warm. Their cold responses
were 22,792, 10,616 and 3,655 bytes. Peak memory was below 232 MiB across
these cases. The separate cold object-store simulation needed 7, 12 and
50 reads respectively. The broadest rate request peaked at 582,340 KiB
on its warm run and disclosed incomplete evidence.

## Release checks

CI checks PRs against `main`, the clean successor and the accepted A, B/C and D
branches. The review branches disable automatic Git deployments.
Use a full clone and read-only CI.
Run the five checks above after `make setup`, then both audits.

```sh
npm --prefix frontend audit --omit=dev --audit-level=low
npm --prefix frontend audit --audit-level=low
```

The [earlier worker checks](https://github.com/Bet-Zero/nbatools/commit/506778206e48ba0365dac2b0f596cde0d5141f3b)
remain relevant. A separate **simulation** added a game and applied a later
scorer correction after restoring the worker. Both layouts and both input
paths showed Anthony Davis's assists change from 55 to 62 to 61. The current
[live archive check](data.md#start-from-the-complete-product) is independent
of that exercise.

On December 15 a clean local build ran the ten Python 3.12 handlers from
`@vercel/python` 42.0.0 with the production frontend built on Node 24. It
used a signed loopback object store with the prepared physical keys and the
real reader. The largest unpacked function was 219,233,877 bytes. The opening
search took 1.81 / 0.08 seconds cold / warm in English and 0.92 / 0.06
structured. The two-season quarter board took 4.80 / 1.40 seconds with
a 16,150-byte reply. Three concurrent replies agreed, a fourth received 429
and a subsequent request succeeded. Peak RSS was 377 MiB. A delayed storage
read returned 504 and a retry recovered. These checks cannot establish hosted
build size, placement, cache reuse, cost or speed.

## Release decision

**Production remains on hold.** The preview candidate is
[`8a4b2032`](https://github.com/Bet-Zero/nbatools/commit/8a4b20322bbe978b4d11eb7e07912d45a6a73757)
on `codex/nba-release-renewal-production-gate`. Its [manual CI](https://github.com/Bet-Zero/nbatools/actions/runs/50812729768)
and 387 database tests passed. The December 21 live qualification of
`daily-current-138cc28e1416bd05f70c3455` covers 424 games through December 20.
The 355-, 414- and 424-game checkpoints and private evidence are in
[worker recovery](data.md#protected-recovery-and-staging). A separate reader
restored all three from R2 into empty directories on their original commits
and reproduced the release qualification and API samples.
[Run 50947520118](https://github.com/Bet-Zero/nbatools/actions/runs/50947520118)
repeated recovery on a clean GitHub runner and verified all 990 files.
After an R2 HTTP 500 interrupted the first run, only missing objects were
created. The two runs added 212 objects (42,815,145 bytes) in total.
The December 4 pointer and production deployment stayed unchanged.

For [read-only initialization](data.md#read-only-development) on a fresh
checkout of the revision above, use `--pin` with the listed generation and
manifest SHA-256
`b3ec4074617fed28543242f337eb26bff4de27b22c3c3e54f7b277aba8e7d122`.
The default command still follows production. No recovery key is needed.

Vercel preview `dpl_7LWciHX99WtZwTWo92j35ctE7gaK` passed
anonymous blocking and authenticated service checks. Cold and repeat searches
took 3.30/0.32 s in English and 2.26/0.25 s via the structured API.
Hosted Chromium checks passed at 1366 and 375 px with keyboard and touch.
Across 99 logged requests, the maximum server time was 4.72 s and the highest
reported process memory was 303 MiB. Quarter and action coverage is limited.
Keep this preview pinned for review. Renew the release for production.
The first missing prior-day game or a schedule older than 24 hours blocks staging.
A fresh Codex environment verified [read-only development](data.md#read-only-development)
against all 791 files of the held December 4 generation. Keep the restricted
worker, original inputs, qualification and component checksums out of the
application bucket. Reproduce any earlier worker on its exact original checkout.

- Vercel reported an active Hobby team, protected previews and existing
  preview R2 configuration. Confirm permitted use and remaining builds,
  invocations, CPU, memory, transfer and daily deployments before staging.
  The project uses 10 functions against the recorded limit of 12. The daily
  limit is 100 deployments. Use the rolling 30-day dashboard
  and the separate 24-hour deployment count.
  The live and preceding deployments were marked as rollback candidates.
  The separate rollback permission check returned 403. Verify authority
  before the production transition without performing a rollback.
- Confirm R2 Standard and **account-wide** storage and operations for the
  month. The [free tier](https://developers.cloudflare.com/r2/pricing/)
  includes 10 GB-month, 1 million Class A and 10 million Class B operations.
  Check the account, including other projects, again before each remote step.
  Count in-flight, retained and missing objects, inventory pages, GETs,
  HEADs, hosted traffic and retries. Software limits cannot cap a provider bill.
- Verify existing read-only runtime access and a separately authorized
  inventory, read and create-only staging context. The protected main-only
  environment is not a PR writer. Keep secrets, captures and backups out of
  builds, releases, logs and PRs. Use only standard
  [public runners](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

[PR #859](https://github.com/Bet-Zero/nbatools/pull/859) installed the manual
staging gate, checks and build suppression. [PR #860](https://github.com/Bet-Zero/nbatools/pull/860)
pinned the corrected worker at main revision [`7930b22b`](https://github.com/Bet-Zero/nbatools/actions/runs/50817462366).
[PR #861](https://github.com/Bet-Zero/nbatools/pull/861) at `a00b24ea`
limited the continuation to 25 missing objects, 5,040,750 bytes, 4,300 reads
and 50 list pages. It checks metadata and body in one GET per pass.
All three ignored builds were canceled. The protected `r2-publication`
environment must allow only main and require the owner without admin bypass.
Keep its existing publication credentials and separate bucket-only
`WORKER_RECOVERY_READ_ACCESS_KEY_ID` and `WORKER_RECOVERY_READ_SECRET_ACCESS_KEY`.
[Staging run 50942029678](https://github.com/Bet-Zero/nbatools/actions/runs/50942029678)
binds the [aggregate decision](data.md#protected-recovery-and-staging).
Do not redispatch or rerun it. Require successful post-merge and exact
worker CI before accessing storage. Confirm the
exact worker, generation, manifest, capacity and recovery before approval.
The fixed runner rechecks both older archives, the release archive, its live
qualification and CI. It limits staging to 100 list pages, 6,500 reads and
the approved increment within 250 creates and 60 MB. Recovery reads are
separate. Require a new clean materialization and unchanged held pointer and
ETag. A partial run confers no retry authority.

**Preview pairing.** Immediately recheck the protected project, serving alias,
data pins, age and all due games before deployment. Use only the existing
project. With an authenticated Git deployment, scope the two nonsecret
candidate pins below to **Preview** on the exact reviewed branch and verify
the Git SHA and target. Omit the production target. For CLI deployment
use a fresh source-only directory, an authorized Vercel CLI session and
the verified project and team IDs in `VERCEL_PROJECT_ID` and `VERCEL_ORG_ID`.
Keep its authentication outside the archive. Preview targeting and an explicit
project guard production. `--skip-domain` is documented for production aliases.
Supply the approved full SHA and data pins as `revision`, `generation` and
`manifest`. Keep the private preparation directory (`prepared`) and its
independently approved digest (`approved_sha256`) outside the upload.
Never pass a write credential to Vercel.

```sh
set -eu
test "$(git rev-parse HEAD)" = "$revision"
test -n "$VERCEL_PROJECT_ID"
test -n "$VERCEL_ORG_ID"
test -n "$generation"
test -n "$manifest"
worktree=$(mktemp -d)
src="$worktree/site"
mkdir "$src"
git archive "$revision" -- . ':(exclude)docs' ':(exclude)tests' ':(exclude)data' ':(exclude).env*' > "$worktree/source.tar"
tar -xf "$worktree/source.tar" -C "$src"
DATA_SOURCE=local .venv/bin/python - "$prepared" "$approved_sha256" "$generation" "$manifest" <<'PY'
import sys
from pathlib import Path
from tools.preview_storage import verify_deployment_pins
verify_deployment_pins(Path(sys.argv[1]), *sys.argv[2:])
PY
vercel deploy "$src" --environment preview --skip-domain \
  --meta "reviewedGitSha=$revision" --env DATA_SOURCE=r2 \
  --env "NBATOOLS_DATA_GENERATION=$generation" \
  --env "NBATOOLS_PREVIEW_CANDIDATE_MANIFEST=$manifest"
```

Confirm READY, the immutable project URL, build and function sizes, team-only
access, unchanged production alias and disabled feedback. Before any search or
builder lookup, use the existing approved authenticated session for that exact
origin in a protected process. The verifier first requires an anonymous block.
Use `preview_session(origin)` for a new session on managed networks. It uses
the HTTPS proxy and certificate roots without ambient logins. The verifier
checks the actual shell, two cold/warm pairs on matching workers, health,
freshness, readiness, every sampled game ID and four independent answers.

```python
from tools.preview_verification import verify_candidate

tree = prepared / "data/generations" / generation
print(verify_candidate(session, origin, tree, manifest))
```

A warm first call, different workers or missing measurements leave cold behavior
unproven. Never retry to select a favorable result. Check actual usage, latency,
sizes, memory and concurrency. Pace desktop and phone checks within the public
limit. Check both input paths, inspection, links, saves, exports and missing
evidence. Recheck the held pointer and production identity. Stop on failure
without promotion, schedule changes or object deletion.

**Production authorization.** After a green preview, separately approve the
exact code and compatible fresh release, protected backup, conditional
activation, rollback and scheduler handoff. Recheck the served version, prior
pointer bytes, ETag and last deployment. Review the integration diff first. Resolve the old
`tools/delivery_scope.mjs` modify/delete conflict together with the rebuilt
`vercel.json` that disables Git deployments. Account for the main-only preview
workflow and its policy test when retiring the one-use staging path. Preserve
the owner gate and reviewed recovery path. Keep legacy jobs until an explicit coordinated
handoff. Verify the final merged application against the preview, renew data
and register the reviewed [first release](data.md#verify-the-first-release)
on the exact scheduled worker. Build production without preview or
generation overrides. Hold traffic changes until the matching data and
rollback are available. Test the initial switch and independent restore.
The December 20 candidate returned 105 Wembanyama blocks in the offline
switch from the December 4 backup. The verified rollback restored all prior
pointer bytes, 82 blocks and the stale status. A stale ETag failed to write.
Jokić's 2023–24 total remained 2,085 throughout.
On failure stop updates, verify the prior manifest and restore the original
pointer only if still owned. Use [Instant Rollback](https://vercel.com/docs/deployments/rollback-production-deployment)
to the immediately preceding production deployment. Verify both identities,
cutoff, answers and the actual freshness state. Never overwrite a competitor.

The [manual trial](https://github.com/Bet-Zero/nbatools/actions/runs/48947914144)
and [restore](https://github.com/Bet-Zero/nbatools/actions/runs/48955616332)
passed. The [existing monitor](https://github.com/Bet-Zero/nbatools/actions/runs/48987506543)
reported a readiness failure on the December 4 generation. Scheduled delivery
is unproven. Replace the trial, monitor and restore schedules together with the
[disabled handoff](data.md#disabled-operations) after verifying delivery,
protected storage and permissions. Preserve the manual publication environment.
Give the approved scheduled worker only inventory, reading, immutable creation and
conditional pointer access, with separate private backup access and no deletion.
The running site uses read-only credentials. Daily jobs need neither a code
deployment nor owner review. Keep retention in simulation. Accept live operation
only after the next real automatic update is visible on the website within
24 hours of game completion. Check missed-job alerts, retry behavior,
backup restoration and fresh read-only initialization against the activated
generation before closing out the original worker.

## Expansion checkpoint

Claude passed A at `14066bbf` (identical public tree `8386032e`) and
[B/C in #855](https://github.com/Bet-Zero/nbatools/pull/855#issuecomment-7707579762)
at `4e40d5371007b5d5189e2d1b5e19aab7a716f8bb`. The owner accepted Claude's
[final pass on D and the full A–D foundation](https://github.com/Bet-Zero/nbatools/pull/857#issuecomment-7732950738)
at `67fd65353051b646e6afa6bba978519f78a3f01d`. All three required corrections
passed. Claude reproduced the held snapshot and [offline actions](#reproduce-the-action-sample-offline).
The separate clocks rebuild and hosted behavior were outside that verification.
The agreed foundation is complete. Keep [pandas](#local-calculator-comparison).

Resume at the [release decision](#release-decision). The exact preview worker
is on `codex/nba-release-renewal-production-gate`. Use
`codex/nba-preview-recovery-production-gate` for the backup helper, inert
templates and these instructions. The December 13
release checkpoint `721f5f4a`, including the isolated worker and recovery
tools, is already an ancestor of the accepted revision. Preserve that branch,
the accepted branch, the old site's schedules and the separate publication gate.

For future work, the review notes conservative bounds for omitted subjects,
extremes and disputed non-shot credits, window cost as conflicts grow,
range-only display above eight changing columns and overly broad conflict
notes. Keep full scoring verification ahead of event scoring. Validation
copy and some English period outcomes were outside the focused recheck.
[Draft #856](https://github.com/Bet-Zero/nbatools/pull/856) at `945ccc8f`
stays inactive pending confirmed included Claude access and separately
authorized, deployment-safe default-branch setup.

## Stat-line checks

Run `.venv/bin/python -m pytest -q tests/engine/test_stat_lines.py tests/interpretation/test_stat_line_language.py`
and, with the data variables set, `.venv/bin/python -m pytest -q -m needs_data tests/engine/test_real_stat_lines.py tests/integration/test_http_transports.py`.
The builder, English, CLI and structured HTTP endpoint all use the same
[analysis schema](architecture.md#versioned-game-analysis). For example, pass
this body to `.venv/bin/nbatools-cli structured-query -` on stdin.

```json
{
  "season": "2024-25", "season_type": "Regular Season",
  "group_by": ["player", "team"], "rank": "desc",
  "analysis": {
    "version": "1", "measures": ["avg_pts", "avg_reb", "total_fg3a", "fg3_pct"],
    "minimums": [{"stat": "games", "minimum": 20, "by": ["player", "team"]}],
    "having": [{"column": "avg_pts", "op": "ge", "value": 12}],
    "rank_by": "avg_pts", "within": ["team"], "top": 3
  }
}
```

### Local calculator comparison

Keep the verified index and pandas. The local experiment covers a positive
box predicate, grouped totals, unique sample pairs and opponent set matches.
Selection order, participation, group assignments, eligibility, ranking,
paging and evidence stay in the app. No alternate route, DuckDB dependency
or prepared data is added to the public runtime.

**B/C recheck.** At `44610574ced570e91ab1c20079c1801701a85f48` on
`clocks-92425ddae92e39a0e060630d`, each cell is median cold/warm seconds
from three fresh Linux processes, rotating execution order. All 72 full
response hashes matched within workloads, including uncertainty and ties.

| Workload | Index | Index + DuckDB | Parquet | Parquet + DuckDB | Response bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Playoff gains, eight seasons | 1.801 / 0.975 | 1.725 / 1.035 | 1.928 / 1.362 | 1.803 / 1.321 | 27,332 |
| Repeat qualifiers, six seasons | 1.389 / 0.855 | 1.496 / 0.975 | 1.830 / 1.089 | 1.630 / 0.972 | 3,679 |
| English wins example above | 0.916 / 0.099 | 1.008 / 0.092 | 1.015 / 0.085 | 0.923 / 0.110 | 22,792 |

Use the [playoff comparison](product.md#compare-and-calculate-locally) for 2018–19
through 2025–26 by player and season. Keep the 50/10 floors at that grain,
positive PPG gain and maintained FG%. Return the top 15 with PPG, FG%, FGA,
RPG, APG, FTA/FGA, points and 3P% on both sides. Repeat qualifiers is the
2018–19 through 2023–24 top-five defense question with both 25 PPG and 7 APG.

Index reads took 362 and 180 ms cold (5.86 and 7.51 MB of distinct files).
Pandas totals and matching took 4.8 and 4.2 ms against 34.8 and 24.8 ms with
DuckDB. The 76 ms cold gain on comparison was smaller than the difference
in import time. Indexed cold CPU seconds were 2.19/2.11 and 1.80/1.91 for
pandas/DuckDB. Median warm peak RSS grew from 244 to 294 MiB and 216 to
263 MiB. Parquet plus DuckDB reached 422 and 388 MiB. The same four modes
matched on 15 additional checks including drills, refusals, three overlapping
queries, a forced timeout and subsequent recovery. Revisit if a workload
spends material time in operations the calculator can replace.

**Delivery A baseline.** At `ed3736b2` on `clocks-92425ddae92e39a0e060630d` each cell below is median
cold/warm seconds from three fresh Linux processes, one repeat per process,
20 groups per page. The timer includes imports, validation, admission, reading,
calculation and JSON serialization. All 96 full response hashes matched within
each workload. Wall time includes local filesystem caching.

| Workload | Index | Index + DuckDB | Parquet | Parquet + DuckDB | Response bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| English wins example above | 0.830 / 0.056 | 0.793 / 0.100 | 0.883 / 0.120 | 0.829 / 0.158 | 22,792 |
| Opening stat line, structured | 0.517 / 0.041 | 0.607 / 0.068 | 0.597 / 0.067 | 0.606 / 0.077 | 8,566 |
| 40-point losses, distinct games | 3.506 / 2.555 | 3.180 / 2.506 | 4.212 / 3.654 | 3.834 / 3.664 | 3,754 |
| Playoff team leaders | 1.335 / 0.915 | 1.441 / 0.876 | 1.441 / 0.894 | 1.475 / 0.986 | 29,713 |

Both broad samples span 1996–97 through 2025–26. The playoff board uses games
with a point, grouped by player, team and season. It requires 5 games, 40 FGA
and 3 RPG, then takes the top three FG% ranks per team-season with ties. It
also returns PPG, APG, RPG, total turnovers, 3P%, FT%, 3PA and FGA. The 1,217
rows include one extra tie. With the index, median cold read time was 318 ms.
The measured predicate and reductions took 2.2 ms in pandas versus 18.2 ms in
DuckDB. Cold process CPU was 1.74 versus 1.81 seconds. On 40-point losses the
index opened 35 distinct files (18.4 MB) cold. The Parquet partition payload
was 12.1 MB, but verification, reading and type restoration took 1.51 seconds
versus 1.03 seconds for the index. Median warm peak RSS was 433, 471, 560 and
572 MiB respectively.

Four more paired trials on the indexed broad searches also matched. Across
seven pairs, the 40-point search took 3.151 / 2.529 seconds with pandas
and 3.095 / 2.506 with DuckDB. The grouped search took 1.335 / 0.872
and 1.441 / 0.892 respectively. The small difference on the loss search
was within run-to-run variation. DuckDB used about 38–48 MiB more memory
warm. The timed work only replaces a few milliseconds of arithmetic.
The A workloads excluded joins. Neither experiment replaces the whole engine with SQL.

To repeat, select the [local candidate](data.md#rebuild-the-candidate) and
run in a fresh shell with a private scratch directory. DuckDB 2.0.1 used
68 MiB installed. Preparing and comparing all 60 partitions exactly took
12.2 seconds and 14 MiB including receipts. Use the same body in every mode.
The tool reports logical source bytes and prepared payload separately.

```sh
scratch=$(mktemp -d)
uv pip install --target "$scratch/lib" duckdb==2.0.1
export PYTHONPATH="$scratch/lib"
for competition in "Regular Season" Playoffs; do
  .venv/bin/python -m tools.measure_calculator "$scratch" 1996 2025 "$competition"
done
for mode in baseline duckdb parquet parquet-duckdb; do
  .venv/bin/python -m tools.measure_search "$mode" "$scratch" < request.json
done
```

The optional tool uses one restricted connection per admitted request, one
thread, 128 MiB calculator memory, no spill and the shared deadline. It checks
partition hashes, inventory, generation, schema and definition version. All
modes agreed on drills, empty results, uncertain appearances, ties, refusals
and changed-generation errors. Three overlapping searches (both broad queries
and a common one) completed. A forced 25 ms timeout returned 504 and the
following short and broad answers matched their original digests. A direct
deadline test also interrupted active SQL. Hash and generation mismatches and
an unlisted file were refused. Hosted
latency, deployment size and free capacity remain unverified.
