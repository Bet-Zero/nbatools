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
small independent source extracts for known answers. Keep future pure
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
final scores and orders exact fractions from raw player rows. Review the shared
selection path and independently check another compatible combination of
inputs before accepting this milestone. Routine CI checks main and the reset branch on pushes and incoming PRs.

## Release safeguards

CI uses locked installations, static checks, offline tests, website tests,
a build and dependency audits. Runtime npm advisories block CI. Development
advisories are reported separately. The data trial and clean restore are
separate, manually invoked operations on this branch. Neither publishes data.

Git deployments are disabled here. The production monitor and scheduled trial
continue under the existing main branch. Keep deployment settings, active data,
credentials and production jobs unchanged. A future release requires owner
approval, passing checks on the proposed revision, independent answer verification,
readiness, tested rollback and a verified backup. Restore protected publication
and monitoring checks before enabling any writer. Retain the last good version
when any check fails.
