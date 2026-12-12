# NBA Tools roadmap

Where the project is going, in order. Rules are in `AGENTS.md`; current status
and the next action are in the Resume checkpoint of
`working/nba-tools-completion-program/README.md`. Earlier roadmap text is in
Git history (`git show 3c34eca8:ROADMAP.md`).

## Destination

A person asks an ordinary, reasonably specific NBA statistics question and gets
the correct answer, with the subject, conditions, sample and metric they asked
for. Natural search is the front door; the same engine serves the API and CLI.
Nobody should have to learn special wording.

Scope is 1996-97 onward. The destination covers summaries, records, finders and
counts, rankings, comparisons, splits, streaks, stretches, playoff history,
with/without a player, and qualified specialized stats. Guided builders and
profiles come later. Salary and trade-rule engines are a different project.

## Order (B, 2026-12-06)

| # | Milestone | What "done" means |
| --- | --- | --- |
| 1 | **Answer more questions correctly** (the main job) | The question scoreboard (`make question-scoreboard`) rises on the live site; baseline 2026-12-06: 76 of 111 correct. **Wording work is done (B, 2026-12-12) when two fresh scoreboard batches in a row (about 30 unseen everyday questions each, expected answers written first) each have at most one real wording miss on their first live run.** Data gaps and errors in the case itself don't count. After that, a wording is fixed only when a real user's question fails. Includes the original Core-1 list: the twelve K01-K12 groups and the 46 original with/without questions, now answered under B's box-score decision in `docs/reference/query_guide.md`, for every player, not one team at a time. |
| 2 | **Routine data lane** (this is what "Live" means now) | New current-season games arrive automatically with automatic checks, keep-last-good on failure and automatic backup. B turns it on once. "This season" questions then answer with data no more than a day old. |
| 3 | **Language comparison** | Try one bounded alternative, such as a constrained AI translator into the existing structured request, against the scoreboard with a fixed budget and stop point. Paid access needs B. |
| 4 | **Extend** | More combinations, source-dependent stats and later guided surfaces. |
| — | **Runtime** | Latency and cost work when a measured problem appears. |

## Rules that shape the plan

- Core-1 is finite and nothing in it is dropped. A refusal doesn't count as a
  pass; a requirement blocked by data stays on the list with the missing data
  named.
- A capability is done when it answers correctly on real data, survives
  unfamiliar wording, and works on the live site.
- Fix interpretation in shared logic, not per phrase. No rewrite.
- AI models never supply NBA values or run unrestricted generated code or SQL.
