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

## Performance and costs

Measure in fresh processes after a change to readers, selection, ranking or
serialization. Include the opening leaderboard, a multi-season participation
filter and a career. Use `tools.measure_search` with the same JSON the client
sends. The first call includes application imports. The second reuses process
caches. File opens include verification. Local timings cannot establish network
or platform latency.

The query functions have 1,024 MiB and 20 seconds. The native handler allows
17 seconds including a 0.5-second response reserve. Keep serialized replies
below the [platform limit](https://vercel.com/docs/functions/limitations) and
measure actual hosted cold and warm queries before switching. Confirm the
account's remaining function, build and bandwidth allowances. Local checks
cannot verify billing headroom.

For this data build the initial object comparison against the held generation
projects 212 additional data and manifest writes, 41,887,328 bytes. It reuses
779 existing objects. Check origin availability, backup and pointer costs
separately. The largest core replay step needed 11 changed data and manifest
objects, about 4 MB. At two full attempts per day for 31 days, allowing two
extra writes each, that is 806 Class A operations. Three full 990-object read
passes per attempt would be 184,140 Class B operations, before monitoring,
failures and website traffic. The [R2 Standard free tier](https://developers.cloudflare.com/r2/pricing/)
includes 10 GB-month, one million A and ten million B operations per month.
Recheck existing usage and retention before authorization. Do not assume that
a local projection or a previous inventory represents current free capacity.

## Release safeguards

Routine CI checks pushes and incoming PRs for `main` and the clean successor.
The workflow uses full history and read-only permissions. Run `make setup`,
`make check`, `make test`, `make test-data` with the selected root and generation,
`make test-web`, `make build` and both audits on the integrated commit.

```sh
npm --prefix frontend audit --omit=dev --audit-level=low
npm --prefix frontend audit --audit-level=low
```

Runtime advisories block CI. Development advisories are reported separately.
The public repository uses standard GitHub-hosted runners. Recheck costs if
visibility, runner type or stored artifacts change. Git deployments and stored
feedback stay off. Acquisition and restore workflows on this branch are manual.

Run the [isolated update and recovery checks](data.md#rehearse-updates-and-recovery)
and have an independent reviewer verify a new combination on the exact candidate.
Owner authorization must cover a specific revision and generation, cost checks,
the protected backup, rollback and the single scheduler responsible for each job.
Keep the existing monitor and recovery path until their replacements are verified.
Authorization to build does not permit publishing, activating a writer or deleting
objects. Hold or restore the previous compatible code and data on failure.

After separately authorized deployment, verify both screen sizes, both input
paths, readiness, source identity, latency, a clean backup and rollback. Require
a subsequent real automatic slate on the website within 24 hours of game completion
before calling the replacement live.
