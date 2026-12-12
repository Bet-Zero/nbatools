# NBA Tools

A fan should be able to ask an ordinary NBA statistics question and get the answer
they asked for, including every condition. The website should show the answer first,
then the sample, source dates and supporting rows. A fan should be able to check
why a game counted.

This branch preserves the data pipeline, website and reusable calculations.
Statistical search is unavailable during the reset. The [statistical reference](statistics.md)
records earlier capabilities and basketball decisions for future work.

## What counts as a completed answer

- Preserve the subject, opponent, statistic, period, conditions, grouping and requested
  order. Ask for clarification if different readings would materially change the answer.
- Calculate from qualified NBA data. Show the cutoff, sample size, relevant exclusions,
  units and any ranking minimum. Distinguish zero matches from incomplete coverage.
- Make totals, supporting rows, labels and saved views agree. Verify against source
  arithmetic or controlled examples independent of the implementation.
- Explain missing data or unsupported combinations. A valid question remains unfinished
  until it can be answered correctly. Never substitute a broader question.

## Roadmap

1. **Recoverable data.** Restore a verified backup on a clean machine, replay acquisition
   inputs, rebuild derived tables and detect bad or missing rows without a query engine.
2. **Composable statistics from the first implementation.** Start with structured requests.
   A single set of operations must support different subjects, metrics, predicates, windows,
   groupings and output choices. Demonstrate that the same qualifying games produce a list,
   count and aggregate. Change the filter order to distinguish matches within the last ten
   games from the last ten matches. Verify both against the same independent sample.
3. **Wider basketball coverage.** Recombine those operations for comparisons, rankings,
   periods, participation and historical questions. Prove a new combination works across
   eligible seasons and reports any coverage gaps without adding a handler for that question.
4. **Natural language.** Translate familiar and unfamiliar wording into the same validated
   requests. Test meaning without NBA files. Check separately that equivalent requests
   produce the same results. A language model may propose a request but cannot supply
   statistics or execute unrestricted code or SQL.
5. **Release readiness.** Verify the answers, filters and supporting rows on phone and
   desktop, including reopened links. Show completed games within 24 hours, safe errors, recovery and
   rollback before seeking release approval.
