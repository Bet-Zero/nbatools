# NBA Tools completion program

## Resume checkpoint

**Reset by the owner (B) on 2026-12-06.** The project spent most of its effort
on data paperwork and per-update releases instead of answering more questions.
`AGENTS.md` and `ROADMAP.md` were rewritten around the main job. Start from
current `main`. Previous checkpoint:
[3c34eca8](https://github.com/Bet-Zero/nbatools/blob/3c34eca86bd021baa36fe9deb739ccc43bfab88c/working/nba-tools-completion-program/README.md).

**Lead:** whichever agent B is working with (Claude as of 2026-12-06).

### Where things stand

- **The live site** (nbatools.vercel.app) answers questions from 1996-97
  through **December 4, 2026** (data generation
  `qualified-current-core-2026-v2-20261205`; December 3 is the rollback).
- **Who played comes from box scores everywhere** (owner's rule in
  `docs/reference/query_guide.md`, PRs #733 to #744): team records with or
  without a player, player stats with or without a teammate, games missed,
  played checks in a team's last N games, original windows, "what team was X
  on, on date D", and one-word names in a team record. Games a box score
  can't settle are left out and counted in the answer. The official reports
  still supply reported reasons (Rest) and the exact MM:SS behind a minutes
  bound. A "rested" question whose rows span two teams refuses.
- **Original Core-1 list:** K08 is 17 answered / 25 missing data / 4 current
  season. 24 of the 25 are one question in different wordings ("Lakers record
  with Anthony Davis out", 2025-26). The live site now answers it under the
  box-score rule (the Lakers' record, and that Davis didn't play for them that
  season); the ledger hasn't been re-scored yet.
  [Ledger](core1-acceptance-map.json) · [Original list](acceptance-baseline-pr582.md)
- **Question scoreboard** (`make question-scoreboard`, 111 fan-style
  questions, live site): **103 correct, 5 wrong, 3 refused, 0 errors** after
  PR #756 (2026-12-08; 21 also had a number checked against the public
  record). Since 94 / 12 / 5 / 0 after #749: two-player choices (#751), team
  records from plain wording (#752), names, spaced seasons and slang (#753),
  full-season boards and playoff title answers (#754), a cut game list says
  how many matched (#755), and `<player> stats vs <team>` gives his averages
  (#756). Earlier: 89 / 17 / 5 / 0 after #746, baseline 76 / 25 / 10 / 0 on
  2026-12-06. The 8 remaining misses, by cause:
  1. **Owner question (1):** "how many times have the Warriors beaten the
     Cavs in the Finals" counts Finals games won (15); series won would be 3.
  2. **Names that need a famous-player default (2):** "compare LeBron and
     Jordan" and "Tatum or Brown" now refuse and list the candidates instead
     of guessing; the cases expect Michael Jordan and Jaylen Brown.
  3. **The data says otherwise (2):** "Bucks with Giannis" (the data has him
     on Miami in 2026-27) and "Nuggets when Jokic doesn't play" (he hasn't
     missed a game this season). Both answers are honest; the cases may need
     re-scoping.
  4. **Other (3):** Westbrook's 2016-17 list shows 25 of 42 games (now says
     so; the case wants all 42), "best defensive team this year" refuses, and
     an off-topic question ("pizza") is answered with Celtics games.

### Next actions, in order

1. **Product work: fix the scoreboard's remaining misses**, shared logic
   first, and report the scoreboard to B weekly in plain English. Next: the
   off-topic refusal ("pizza"), "best defensive team", then famous-name
   defaults in comparisons (Jordan, Brown). Known gaps found on the way:
   "Jokic triple doubles" (no season) refuses as ambiguous; "last 30 games
   with 20 points" lists only 25 (the note says so); "last time LeBron scored
   20" returns a 25-row list; "highest scoring season ever" and "best scoring
   season of the 2000s" don't rank per season; "lebron 30 piece and 10
   boards" drops the second condition; "who won the finals 2 years ago"
   lists every title; average against a bar ("is he averaging 25 points")
   keeps the game list.
2. **Alignment pass:** steps 1 to 5 are done ([alignment-pass.md](alignment-pass.md)).
   Step 5 (the data/question wall) finished with PR #744: every who-played and
   team-on-date decision now comes from box scores (rule in
   `docs/reference/query_guide.md`), and the ledger filters, appearance
   lists, dated membership and their tools are gone. The question side still
   reads the official reports for listed-only names, report MM:SS and
   reported reasons. The source packs are only used by publication and
   backup now and move to the routine data lane work. Step 6 (branch
   cleanup): B approved on 2026-12-07. Agent sessions can't delete branches,
   so the reviewed list and a script are in [branch-cleanup](branch-cleanup/README.md)
   for B to run once.
3. **Routine data lane** (roadmap milestone 2) can be built now that step 5
   is done ([design](routine-data-lane.md)); retire the source packs there.

### Parked (don't work on these unless they cause a wrong answer on the site)

- Codex PR #726 (v3 current-season upload awaiting owner approval) and the
  manual per-update publication cycle. Current-season data stays at December 4
  until the routine lane is on.
- Maxey–Embiid split, rounded team minutes on 356 team-games, native quarter and
  half data, Advanced rate follow-ups, alternate-source clock chronology, count
  revisions, storage-headroom measurement.
- Agent 2, DQ-005, K12 cold-start work, the closed 484-rate investigation, and
  historical PR #462.

### Blocked / needs B

- Whether "how many times have the Warriors beaten the Cavs in the Finals"
  should count series (3) instead of games (15). Asked 2026-12-08.
- Running the branch-cleanup script ([branch-cleanup](branch-cleanup/README.md)).

Later, once: turning on the routine data lane, after a
week of shadow runs ([design](routine-data-lane.md)).
