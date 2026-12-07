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
  questions, live site): **89 correct, 17 wrong, 5 refused, 0 errors** after
  PR #746 (2026-12-07; 17 also had a number checked against the public
  record): "Kobe
  games with 80+ points", "times Giannis scored 50" and similar now search
  every season when the current one has none (owner decision). Four of those
  cases' checks were corrected in PR #747 to accept a one-row game list in
  place of a count section; the public-record values are unchanged. Earlier:
  83 / 23 / 5 / 0 after #737, baseline 76 / 25 / 10 / 0 on 2026-12-06. The
  remaining misses, by cause:
  1. The wrong kind of answer for the wording (about 13): averages come back
     as a game list ("how many points is Shai averaging", "Giannis rebounds
     last 5"), "Lakers last 10 games" and "Knicks lately" give games instead
     of a record, "compare LeBron and Jordan" and "Tatum or Brown" show one
     player, all-time head-to-head shows a comparison, Finals and playoff-run
     questions list games, "Nuggets when Jokic doesn't play" and "Bucks with
     Giannis" aren't read as team records, "30 piece" isn't a points bar.
  2. Reading a name (2): "what did lebron average in 2019-20" loses LeBron;
     "luka doncic stats vs the celtics" refuses.
  3. Odd formats and spans (4): "2015 16", "bubble season", "highest points
     per game in a season since 1997", and an off-topic question answered
     with Celtics games.
  4. Data (2): Westbrook shows 25 of his 42 triple-doubles in 2016-17; "best
     defensive team this year" refuses.

### Next actions, in order

1. **Product work: fix the scoreboard's biggest miss groups**, shared logic
   first, and report the scoreboard to B weekly in plain English. Next is
   group 1 above (the wrong kind of answer for the wording), starting with
   averages and team records that come back as game lists.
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

Nothing right now. Later, once: turning on the routine data lane, after a
week of shadow runs ([design](routine-data-lane.md)).
