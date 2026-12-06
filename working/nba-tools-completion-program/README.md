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
- **With/without a player** answers exist for a few published teams
  (Cleveland, Lakers, Boston, Golden State, Phoenix). The box-score rule (B,
  2026-12-06, in `docs/reference/query_guide.md`) lets this work for every
  player from data already held; the engine doesn't do that yet.
- **Original Core-1 list:** K08 is 17 answered / 25 missing data / 4 current
  season. 24 of the 25 are one question in different wordings ("Lakers record
  with Anthony Davis out", 2025-26). Under the box-score rule the answer is
  that Davis didn't play for the Lakers that season, plus the Lakers' record.
  [Ledger](core1-acceptance-map.json) · [Original list](acceptance-baseline-pr582.md)
- **Question scoreboard:** not built yet; part of alignment step 3.

### Next actions, in order

1. **Finish the alignment pass** in [alignment-pass.md](alignment-pass.md):
   six steps, one PR each, then it ends. Decisions A–D in that file are
   waiting on B; do the steps that don't need them first (GitHub checks
   except the Python versions, manuals, one question-testing system plus the
   scoreboard baseline).
2. **Product work** starts after step 5 of the pass (the data/question wall),
   which also applies the box-score rule so with/without works league-wide.
   Then fix the biggest groups of wrong or refused scoreboard questions,
   shared logic first, and report the scoreboard to B weekly in plain English.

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

Decisions A–D in [alignment-pass.md](alignment-pass.md). Later, once: turning
on the routine data lane.
