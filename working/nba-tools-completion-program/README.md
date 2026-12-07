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
- **With/without a player** team records now come from box scores for every
  team (PR #733, box-score rule in `docs/reference/query_guide.md`). Games
  whose box score is incomplete, or around a trade, are left out and counted
  in the answer. Player stats with or without a teammate and "games X missed"
  now use box scores too (PR #735), and so do played checks in a team's last
  N games (PR #737; a rounded box-score minute that can't settle a minutes
  bound falls back to the official report's MM:SS), and so does the "did he
  play" half of reported-reason questions (PR #739; the reason itself still
  comes from the official reports), and team records over an original window
  ("Lakers record in their last N games vs Boston with X and without Y", PR
  #740), including the data-coverage check for quarter and half records (PR
  #740 also fixed a game being dropped silently there), and "what team was X
  on, on date D" and which team he was on in "how many games did X miss" (PR
  #741). Still on the old modules: the exact report time behind minutes
  questions, and reported-reason rows. A "rested" question whose rows span two teams (a
  traded player's own games) now refuses.
- **Original Core-1 list:** K08 is 17 answered / 25 missing data / 4 current
  season. 24 of the 25 are one question in different wordings ("Lakers record
  with Anthony Davis out", 2025-26). The live site now answers it under the
  box-score rule (the Lakers' record, and that Davis didn't play for them that
  season); the ledger hasn't been re-scored yet.
  [Ledger](core1-acceptance-map.json) · [Original list](acceptance-baseline-pr582.md)
- **Question scoreboard** (`make question-scoreboard`, 111 fan-style
  questions, live site): **83 correct, 23 wrong, 5 refused, 0 errors** after
  PR #737 (2026-12-07, unchanged from #735; 82 / 23 / 6 / 0 after #733, baseline 76 / 25 / 10 / 0
  on 2026-12-06); 13 of the correct ones also had a number checked against
  the public record. Player-with-teammate questions (Tatum without Brown,
  Booker without Durant) now answer live. The
  biggest causes of misses:
  1. "This season", "last season", "last 10" and "lately" sometimes mean
     2025-26 instead of 2026-27 (about 9 questions).
  2. A game search with no season looks only at one season, so "Kobe games
     with 80+ points" says none exist (5).
  3. The wrong kind of answer for the wording: averages come back as a game
     list, "compare X and Y" shows one player, all-time head-to-head shows
     every game, a playoff run lists games, "how do the Nuggets do when Jokic
     doesn't play" and "Bucks with Giannis" give player or game answers
     instead of a team record (about 10).
  4. Slang and odd formats: "2015 16", "bubble season", "30 piece", and an
     off-topic question answered with Celtics games (4).

### Next actions, in order

1. **Finish the alignment pass** in [alignment-pass.md](alignment-pass.md):
   six steps, one PR each, then it ends. B approved decisions A–D on
   2026-12-06. Work the steps in the file's order. Steps 1 to 4 are done
   (GitHub checks, manuals, one question-testing system with the scoreboard
   baseline, and the [routine data lane design](routine-data-lane.md)). Step 5
   (the data/question wall) is in progress: parts 1 (current season is an
   ordinary season) and 2 (team with/without from box scores) are merged.
   "With A and without B" followed by a bare season now reads both players
   (PR #734). Player-with-teammate stats and missed-games counts moved to box
   scores (PR #735; its ledger-only tests were retired under decision B).
   Played checks in a team's last N games moved too (PR #737; its
   ledger-damage tests became box-score cases), and so did the "did he play"
   half of reported-reason questions (PR #739), and team records over an
   original window (PR #740, which also stopped reported reasons cross-checking
   the packages at load time), and "what team was X on, on date D" plus the
   missed-games team detection (PR #741). PR #742 removed the ledger filters
   and appearance selectors nothing called any more; every team-record
   condition, including the played half of "rested and X plays", now goes
   through the same box-score selection. PR #743 moved one-word names in a
   team record ("Lakers record without Reaves") to the team's box scores and
   deleted `_team_appearances`. Still on the question side: listed-only names
   (`_listed_ids`). The data tools (`participation_coverage`,
   `assess_team_membership`) keep the dated membership and
   `game_participation`. Next: retire those with the remaining data-side
   modules, one PR per group (`_participation_observations`,
   `_dated_membership`, `_membership_games`, `participation_source_packs`,
   `pipeline/team_appearance_coverage`), with their paperwork tests and tools,
   and the unused parts of `player_membership` (its route now reads box
   scores). `_team_participation_query` stays: it reads the question.
2. **Product work** starts after step 5 of the pass (the data/question wall),
   which also applies the box-score rule so with/without works league-wide.
   Building the routine data lane (roadmap milestone 2) also waits for step 5.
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

Nothing right now. Later, once: turning on the routine data lane, after a
week of shadow runs ([design](routine-data-lane.md)).
