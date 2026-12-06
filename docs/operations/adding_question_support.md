# Adding question support

How to make a new kind of question work, or fix one that answers wrongly. This
replaces the older feature promotion rules and parser routing guardrails; their
history is in Git. [AGENTS.md](../../AGENTS.md) holds the standing rules.

## Principles

- **Forgive ordinary wording; never invent meaning.** Support full questions,
  fragments, shorthand, typos and reordered clauses. Don't answer a broader or
  nearby question just because one fragment was understood.
- **Keep every part of the question:** subjects, team, season or sample, the
  order of the sample, condition ownership (whose stat a condition is about),
  metric and basis, grouping and ranking. Adding a clause, split or comparison
  must not change who a condition belongs to.
- **If a clause can't be handled, say so.** Don't silently drop it. Ask for
  clarification only when the question is genuinely ambiguous.
- **Fix shared logic, not sentences.** Build reusable interpretation and
  calculation, not lists of special phrasings. A third patch for the same cause
  means the shared representation needs fixing.
- **A refusal doesn't finish a desired question.** It can contain a wrong
  answer temporarily, but the question stays unfinished until it answers
  correctly. A verified zero or empty result is a real answer.
- **Played isn't injured.** Who played comes from box scores (see the
  [query guide](../reference/query_guide.md)); injury, rest and status need
  status data.

## Steps

1. **Write down the target:** example questions, including unfamiliar
   rewordings, and the intended meaning of each. Put this in the PR, not in a
   new document.
2. **Check the data exists.** Reuse what's documented in
   [data contracts](../reference/data_contracts.md). If new data is needed,
   document its source, row meaning, keys and missing-data behavior there.
3. **Make the calculation right**, at the correct grain, with every condition
   reaching the computation.
4. **Make the wording work** across phrasings, and check neighboring question
   types that could collide with it. Common collisions:
   - conference or division opponents versus the conference finals;
   - a team record versus a head-to-head result;
   - comparing two players versus one player's opponent or teammate condition;
   - season leaders versus single games;
   - "top 5" versus "last 5";
   - several named players or teams in one question.
5. **Test it:** focused tests plus Raw QA cases with values from a real source
   (see [testing questions](testing_questions.md)). Have a separate agent
   session review it with wording it chose itself.
6. **Check it on the live site** after the next release, and update the query
   guide if the supported questions changed.
