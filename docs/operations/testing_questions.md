# Testing questions

How to check that questions get the right answers. This replaces seven older
manuals (Raw QA, validation map, filter sweep, parser-examples sweep, smoke
workflow, exploratory review, query fixture); their history is in Git.

## The tools, from most to least used

| Tool | What it answers | Run |
| --- | --- | --- |
| **Focused pytest suites** | Does the code I changed still behave? | `make test-parser`, `test-query`, `test-engine`, `test-api`, `test-output` while editing; `make test-unit` before a PR. |
| **Raw QA** | Do real questions, end to end, give the expected status, route, filters and values? 621 curated questions in `qa/raw_query_answer_corpus.yaml`, grouped into slices under `qa/harness_slices/`. | `make raw-query-answer-qa` (full corpus, fails on any miss). One slice: `.venv/bin/python tools/raw_query_answer_qa.py --corpus qa/raw_query_answer_corpus.yaml --slice public_query_acceptance --fail-on-expectation-failure`. One case: replace `--slice …` with `--case <id>`. |
| **Filter sweep** | When the app accepts a filter phrase, does the filter actually change the answer? Asks each configured question with and without the filter. | `.venv/bin/python tools/filter_execution_sweep.py`. Once per release. |
| **Query fixture** | A small synthetic dataset in `qa/fixtures/` so behavior tests run in CI without real data. | `make query-fixture` regenerates it; `make query-fixture-check` verifies it. |
| **Smoke tests** | Does a handful of real questions still work through the CLI and API? | `make test-smoke-queries`, `make test-phase-smoke`. |
| **Exploratory review** | Finding new gaps: run a batch of sample questions and look at what comes back. Discovery only, not acceptance. | `make exploratory-query-review-slice SLICE=<id>`. Samples live in `qa/exploratory/`. |
| **Parser-examples sweep** | Runs every example in the parser examples doc. | `make parser-examples-sweep`. |

Raw QA, the filter sweep and exploratory review need real data. Run them where
the data is available, or through the read-only real-data validation route in
[deployment.md](deployment.md). Each run writes its report under an ignored
`outputs/` folder; tracked tests and corpus files never depend on those
reports.

## What counts

- **Meaning before numbers.** First check that the answer kept the subject,
  team, season, conditions and grain the question asked for, then check values.
- **Expected values come from real source data or the fixture,** never from the
  app's own output. Two engine paths agreeing is not a check.
- **A refusal is not a pass** for a question the product should answer. Keep
  refusal cases only for genuinely invalid, ambiguous or out-of-scope questions.
- **An all-skipped or empty run is not a pass.** Report executed, skipped and
  failed counts honestly.
- **Machine checks and human review are different claims.** A green Raw QA run
  doesn't mean a person reviewed the answers.

## Adding a question to Raw QA

Add a case to `qa/raw_query_answer_corpus.yaml` with its `id`, `query`,
`category`, `expected_status` and, where it matters, `expected_route`,
`expected_filters` and `hard_assertions` on values from a real source. Add its
id to a slice if it belongs to one. Use unfamiliar wording too, not only the
phrasing the code was tuned on.
