# Contributing to nbatools

Thanks for your interest! Here's how to get started.

## Development Setup

Expected versions:

- Python 3.11 or newer. The site runs 3.12; CI tests 3.12 on PRs and merges and 3.11, 3.12 and 3.13 nightly.
- Node 22 for frontend work (`.nvmrc`). CI uses Node 22.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
npm --prefix frontend ci
pre-commit install
```

## Running Tests

Makefile targets provide deterministic test commands:

```bash
make doctor           # Lightweight local tool/setup check; does not run tests
make test-impacted    # Default for localized changes — tests affected by recent edits (testmon, serial)
make test-preflight   # Broad coverage route — all tests except slow (parallel)
make test-ci-fast     # Local equivalent of the PR CI fast gate
make test-smoke-all   # Stable + phase natural-query smoke suites
make test             # Full regression suite (parallel via xdist)
```

Makefile targets prefer `.venv/bin/python -m pytest` when `.venv` exists and
fall back to `python3 -m pytest` otherwise. You can still override `PYTHON` or
`PYTEST` for unusual environments.

The application-command tiers below apply to affected behavior and risk, not diff
size or every receipt edit. Follow AGENTS.md's verification ownership and reuse
rules: focused author checks, existing CI for standard checks, independent judgment
where required, lead confirmation of applicability and resolved findings. The narrow planning-document CI path
under **Continuous Integration** preserves governance and policy checking.

### Command tiers

| Tier | Commands |
| --- | --- |
| Setup when needed | `make doctor` verifies local tools without running tests |
| While editing / before commit | Focused reproduction and relevant pytest/domain checks; docs changes: `make docs-governance` and `git diff --check` |
| Before merge | Applicable blocking CI and risk/acceptance coverage; fill only missing required coverage through an existing suitable route. Frontend build/lint/tests may be supplied by CI |
| Before release | Full regression and Raw QA public acceptance remain required: `make test`; `.venv/bin/python tools/raw_query_answer_qa.py --corpus qa/raw_query_answer_corpus.yaml --slice public_query_acceptance --run-id latest_public_query_acceptance --overwrite-run-id --fail-on-expectation-failure`. Reuse only applicable successful evidence under AGENTS; preserve release/exact-candidate gates |

### When to use each

| Command               | When                                                                                            |
| --------------------- | ----------------------------------------------------------------------------------------------- |
| `make doctor`         | Lightweight local setup check; verifies tools are present without running heavy tests           |
| `make test-impacted`  | Default for **localized** changes — small, leaf-level edits in a single module                  |
| `make test-preflight` | Broad coverage route for cross-cutting risk; equivalent hosted evidence can satisfy it          |
| `make test-ci-fast`   | Local PR fast-gate route when needed; no mandatory duplicate of applicable CI                    |
| `make test-smoke-all` | Parser/query phase closure when the queue asks for both smoke suites                            |
| `make test`           | Full regression when required by affected risk or release; applicable hosted results may supply it |

### Domain / subset targets

Run a specific subsystem slice when you know which area your change affects:

```bash
make test-unit        # Fast tests only — excludes slow and data-dependent tests
make test-impacted-parser # Impacted parser-marked tests only
make test-impacted-query  # Impacted query-marked tests only
make test-parser      # Parsing helpers, boolean parser, entity resolution
make test-query       # Natural query routing, intent detection, orchestration
make test-engine      # Core command computation, metrics, records, streaks, pipeline
make test-api         # HTTP API layer
make test-output      # Formatting, result contracts, export
```

These do **not** use testmon — they always run every test with the given marker.

### Marker reference

| Marker       | Purpose                                                        |
| ------------ | -------------------------------------------------------------- |
| `slow`       | Long-running tests. Deselect with `-m "not slow"`.             |
| `needs_data` | Requires local CSV data. Auto-skipped when data is missing.    |
| `parser`     | Pure parsing, entity resolution, boolean query parsing.        |
| `query`      | Natural query routing, intent detection, orchestration.        |
| `engine`     | Core command computation, metrics, records, streaks, pipeline. |
| `api`        | HTTP API layer tests.                                          |
| `output`     | Formatting, result contracts, export.                          |

### Testmon + marker interaction

`pytest --testmon -m parser -n0` runs only _impacted_ tests that are _also_ marked `parser`.
This is an **intersection** — it gives fewer tests than either flag alone.
Use this when you want the fastest possible feedback on a specific subsystem.

The domain targets (`make test-parser`, etc.) deliberately do **not** combine with
`--testmon`, so they always run the full subsystem slice.

### When to skip testmon

`make test-impacted` runs serial (`-n0`) and can overselect. Prefer a focused/domain
slice while editing and broader coverage on the stable candidate when risk warrants it:

- The diff touches a high fan-in module: `src/nbatools/query_service.py`, `src/nbatools/commands/natural_query.py`, parser core, the API layer, or shared fixtures/conftest files.
- A previous `test-impacted` run overselects or makes no useful progress after 60 seconds.
- Data files, environment variables, or dynamically loaded modules changed (testmon does not track these).

For high fan-in integration, establish broad coverage equivalent to preflight/full
under AGENTS. Compare selected tests, configuration, relevant code/dependencies,
data generation and conditions; PR fast CI excludes data/slow tests and is not
automatically equivalent. Fill missing required pre-merge coverage once; do not
defer it to main/nightly. Freeze the candidate in isolated state before costly
validation/final review; do not move that checkout while it runs.

### Testmon limitations

`pytest-testmon` tracks file-level dependencies, not semantic ones.
It may miss tests affected by:

- changes in dynamic imports or monkey-patching
- changes in data files or fixtures loaded at runtime
- environment variable changes

Resolve uncertainty about affected behavior and coverage, then run the missing
checks; uncertainty alone is not a reason to repeat all accepted verification.

### Parser examples sweep

Run the full parser examples audit with:

```bash
make parser-examples-sweep
```

This writes ignored artifacts under `outputs/parser_examples_full_sweep/`.
Sweep-only queue items should run the sweep plus the smoke targets named by the
queue; they do not need `make test-impacted` unless code changed.

## Code Style

This project uses [Ruff](https://docs.astral.sh/ruff/) for linting and formatting.
Pre-commit hooks run automatically, or you can run manually:

```bash
ruff check src/ tests/ tools/
ruff format src/ tests/ tools/
```

## Continuous Integration

CI runs on GitHub Actions (`.github/workflows/ci.yml`). Every run executes
`change-scope`, lint, docs governance and both frontend security audits. Tests
run according to what changed:

| Change | Tests |
| --- | --- |
| Only the three planning files (`AGENTS.md`, `ROADMAP.md`, the Resume checkpoint) or Markdown under `working/` | None beyond the always-on checks. |
| Only manual Markdown under `docs/operations`, `docs/reference` or `docs/audits` | `make test-docs` on Python 3.12, plus the frontend check. No Vercel build. |
| Anything else, on a pull request | `make test-unit` on Python 3.12, plus the frontend check (build, lint, tests). |
| Anything else, pushed to `main` | `make test` on Python 3.12. |
| Nightly (06:00 UTC) or manual run | `make test` on Python 3.11, 3.12 and 3.13, plus everything else. |

`tools/delivery_scope.mjs` decides which row applies and explains its choice in
the run summary; anything unusual or ambiguous gets the full checks. The site
runs on Python 3.12.

- **`frontend-security`** fails on any advisory in dependencies that reach a
  visitor's browser. Fix the dependency rather than softening the check.
- **`frontend-security-dev`** audits the whole tree, including development
  tools, and only reports. Fix what it finds when it's cheap, so a red result
  stays meaningful.
- No GitHub branch protection makes these checks required; project policy
  does. `tests/test_ci_workflow_policy.py` and `tests/test_delivery_scope.py`
  guard the workflow's design.
- After changing authoritative routes, result reasons and types, dataset specs
  or Raw QA registries, run `make repository-inventory` to regenerate
  `contracts/repository_inventory.json`.

### Caching

CI caches pip dependencies via `actions/setup-python`'s built-in `cache: pip` option. This avoids re-downloading packages on each run.

**pytest-testmon** is intentionally **not cached in CI**. Testmon is a local development tool (`make test-impacted`) — it tracks file-level dependencies across runs in a developer's working tree. In CI, each run starts from a clean checkout and the testmon database would rarely provide meaningful speedup. The fast CI path uses `make test-unit` (marker-based exclusion, parallel execution) instead.

### `needs_data` tests in CI

Tests marked `@pytest.mark.needs_data` auto-skip when `data/raw/` is absent. Since raw data is gitignored, these tests are effectively skipped in CI. They run only in local environments that have pulled NBA data.

## Pull Requests

1. Fork the repo and create a feature branch.
2. Make your changes with clear commit messages.
3. Ensure `pytest` and `ruff check` pass.
4. Open a PR with a description of what changed and why.
