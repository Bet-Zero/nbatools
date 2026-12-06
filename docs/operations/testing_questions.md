# Testing questions

How to check that questions get the right answers. This replaces seven older
manuals (Raw QA, validation map, filter sweep, parser-examples sweep, smoke
workflow, exploratory review, query fixture); their history is in Git. The
parser-examples sweep, smoke tests and exploratory review were folded into Raw
QA and the scoreboard on 2026-12-06.

## The tools

| Tool | What it answers | Run |
| --- | --- | --- |
| **Focused pytest suites** | Does the code I changed still behave? | `make test-parser`, `test-query`, `test-engine`, `test-api`, `test-output` while editing; `make test-unit` before a PR. |
| **Raw QA** | Do real questions, end to end, give the expected status, route, filters and values? 621 curated questions in `qa/raw_query_answer_corpus.yaml`, grouped into slices under `qa/harness_slices/`. A gate: any miss fails. | `make raw-query-answer-qa` (full corpus). One slice: `.venv/bin/python tools/raw_query_answer_qa.py --corpus qa/raw_query_answer_corpus.yaml --slice public_query_acceptance --fail-on-expectation-failure`. One case: replace `--slice …` with `--case <id>`. |
| **Question scoreboard** | How many ordinary fan questions does the live site get right? See below. | `make question-scoreboard` |
| **Filter sweep** | When the app accepts a filter phrase, does the filter actually change the answer? Asks each configured question with and without the filter. | `.venv/bin/python tools/filter_execution_sweep.py`. Once per release. |
| **Query fixture** | A small synthetic dataset in `qa/fixtures/` so behavior tests run in CI without real data. | `make query-fixture` regenerates it; `make query-fixture-check` verifies it. |

Raw QA and the filter sweep run against the local engine and need real data:
run them where the data is available, or through the read-only real-data
validation route in [deployment.md](deployment.md). Adding `--site <url>` to
the Raw QA tool asks a deployed site instead, which needs no local data. Each
run writes its report under an ignored `outputs/` folder; tracked tests and
corpus files never depend on those reports.

## The question scoreboard

`qa/question_scoreboard.yaml` holds about 100 questions written the way fans
type them (shorthand, nicknames, typos, slang), across every kind of question
the product should answer, plus a few it should refuse. It uses the Raw QA
format and tool, in a separate file because it measures rather than gates:
many of its questions are expected to fail until the product catches up.

`make question-scoreboard` asks the live site each question and grades it:

- **correct:** the answer kept the question's meaning (status, route, and the
  player, team, season, stat and conditions in `result.metadata`), and any
  value check passed. A refusal the product should give counts as correct.
- **wrong:** an answer came back but missed the meaning or a value, or the site
  said nothing matched when something does.
- **refused:** the site declined (unsupported, not understood, no data) where
  an answer was expected.
- **error:** the question crashed or the site didn't respond.

The summary also counts how many correct answers had a value checked against
the public record (`correct_with_value_check`), so meaning-only passes are not
mistaken for verified numbers. Report the four counts and the change since the
last run in plain English.

Rules for the scoreboard file:

- Write the expected meaning from the question, before running it.
- Value checks use public-record facts only, named in `review_notes`. Never
  copy an expected value from the app's own answer.
- Don't reword a question to make it pass. Widen an expectation only when the
  app's answer was right in a form the case didn't anticipate, and say so in
  the case's `review_notes`.
- Add questions; retire one only if it stops being a fair fan question.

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
