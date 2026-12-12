# NBA Tools completion program

## Resume checkpoint

**Reset by the owner (B) on 2026-12-06.** The project spent most of its effort
on data paperwork and per-update releases instead of answering more questions.
`AGENTS.md` and `ROADMAP.md` were rewritten around the main job. Start from
current `main`. Previous checkpoint:
[7eea255d](https://github.com/Bet-Zero/nbatools/blob/7eea255d206aee51b54d972eb7929762cafc35f2/working/nba-tools-completion-program/README.md).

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
- **Question scoreboard** (`make question-scoreboard`, live site), run
  2026-12-12 after #831: **196 of 201 correct**. Original 111: 108 correct.
  Batches 2 and 3 (`sb2_`, `sb3_`): 60 of 60. **Batch 4** (30 fresh
  everyday questions, ids `sb4_`, #828): **28 of 30**. Its first run scored 24.
  Three wording misses were fixed in #829 to #831. Two cases were corrected
  with a note: "best players on the warriors" expects the documented
  subjective refusal, and "wemby blocks last 5 games" also accepts the
  game list. All 5 misses are data, not parsing:
  1. **The data says otherwise (2):** "Bucks with Giannis" (the data has him
     on Miami in 2026-27) and "Nuggets when Jokic doesn't play" (he hasn't
     missed a game this season). Both answers are honest; the cases may need
     re-scoping.
  2. **Data not published yet (3):** "best defensive team this year"
     (defensive rating isn't in the 2026-27 team data), "who scored the most
     points last night" (the data ends December 4), and "rookie scoring
     leaders this season" (no 2026-27 roster experience data).
- **Deploys:** on 2026-12-11 Vercel's Hobby limit (100 deploys a day) paused
  production deploys; 53 of that day's 73 deploys were agent PR previews that
  no check used. #819 turned off deploys for `claude/**` branches (as
  `r2-validation/**` already was). Production deploys resumed on 2026-12-12
  and everything through #831 is live.
- **Since the previous checkpoint (#767 to #807, 2026-12-08 to 12-11):** "show 10 ...
  games" lists 10 (#767); "this month" is the 1st through the last loaded day
  (#768, #769); "with stats" is a display ask, not a teammate (#770); "3
  LeBron and Luka games" refuses instead of listing LeBron alone (#771);
  "biggest wins" with no team ranks every team's games, this season unless a
  season or "ever" is named (#772); "last time ..." gives the single most
  recent game from any season (#773); "first time ..." / "first triple
  double" gives the earliest game, from any season, noting the data starts
  in 1996-97 (#774); "N years ago", "last year", "since 2 years ago" and
  "from 3 years ago to last year" name seasons (#775, #778: "his last
  year", "the last year of", "since the All-Star break 2 years ago" and
  "LeBron and AD both scored 30 two years ago" are left alone); "last time
  lebron scored 40 since 2023-24" and "first time ... since 2 years ago"
  give the one game, not a summary (#777); "LeBron and AD both scored 30"
  and other two-players-in-one-game wordings refuse instead of answering
  for one of them (#779); "how many games in a row have the Lakers won /
  lost" gives the current streak, full team names and "most recently"
  included (#780, #781; past seasons, "did", "ever" and player runs still
  give the longest run); "LeBron 30 piece and 10 boards", "10 dimes", "3
  swipes" and space-joined bars ("LeBron 30 points 10 rebounds") keep every
  condition, and "LeBron vs top teams 25 points and 8 rebounds" stays about
  LeBron instead of a league board (#783); "LeBron's first 3 30 point games"
  are his earliest three (#784); "Lakers allowed 110 points 45 rebounds",
  "conceded" and "surrendered" read the opponents' line (#785); "30 points
  10 rebounds or more" and "30 points or more 10 rebounds or more" keep both
  floors (#787, #788); "how many consecutive games has Curry made a three",
  "has he made a three" and "games with a three in home wins" read at least
  one three, while "a three block game", "a 3 seed", "a three for the win"
  and "beat the Celtics with a three" do not (#789, #790); "players with at
  least 3 30 point games", "in 3 or more games", "at least 3 times", "3 or
  more triple doubles" and a bare season ("2024-25", "2023-24 to 2025-26")
  list every player with that many, with no top-10 cut (#792); "who had /
  which players had ... at least 3 times" and "who scored 30 in at least 3
  games" give the same list (#793, #794); "30-plus" and "30 plus points"
  read 30+ (#795); "LeBron 30 points 3+ times" keeps the 30-point floor
  instead of reading 3 (#796); "LeBron 25 points plus 8 rebounds" keeps both
  floors (#798); "teams with 120 point games" lists every team with one,
  counted ones included (#799); "players with 5 three games" and "teams
  with 20 three games" read threes (#800); "most 30 or more point games" and
  "most 30 points games" rank 30+ point games, while "top 5 points games"
  stays a top 5 (#801, #802); "which player had 30 points 3 times" and
  "players with 3 30 point games" list players with at least 3, "exactly 3"
  keeps exactly 3, and the answer says which (#803); "how many players had
  (exactly) 4 30 point games" and "how many teams had 5 120 point games"
  count that list (#804); "who scored 30 for the lakers at least 3 times",
  "lakers players with (exactly) 3 30 point games" and "how many lakers
  players had ..." rank the team's players by games for that team, and
  "who scored 30 for the lakers" lists their games (#806); "who scored 40
  on the lakers", "lebron scored 40 on the celtics", "who had 15 assists on
  the heat" and "most points scored on the lakers" read the team as the
  opponent, while a team the player has ever played for, "on the lakers
  bench", "who leads in scoring on the lakers" and a question already naming
  an opponent keep it as the team (#807, four reviews). Each had a separate
  review, the real-data check and a live probe; all are live as of
  2026-12-11.
- **Common-wordings groups (#808 to #817, 2026-12-11)**, each with one
  review round, the real-data check and the full suite:
  - "who's leading the league in assists", "the leading scorer" and "the
    2023 playoffs" (#810).
  - "who on the lakers scored 30", "which lakers ..." and "... the most
    times" read the team's players (#811).
  - "who eliminated / knocked out the celtics in 2024" gives the playoff
    series (#812).
  - "over the last year", "last 12 months", "a year ago today", "since last
    season ended" and "compare X to Y" (#813). Rolling windows now cross
    season boundaries, and "days" is no longer read as the surname Days
    (live, "lakers record last 30 days" answered for Darius Days).
  - "highest scoring season ever" ranks single seasons, and "in nba
    history" reads as all time; it was refused (#814).
  - "last time a player scored 40 against the lakers", "who was the last
    player to score 50" and "closest games this season" (#815).
  - "how many straight games has lebron scored 25" (current run), "is
    lebron averaging 25", and "lebron and luka last 5 games / stats" (#816).
  - "lebron stats when he plays the celtics" (#817).
  - "lakers record in finals game 7s" was already right on live.
- **Second round (#821 to #826, 2026-12-12)**, the still-wrong list from the
  first round's reviews, each with one review round, the real-data check, the
  full suite and a live probe:
  - "who led the lakers in scoring last game" and "lakers leading scorer last
    5 games" rank the team's last games (#821; live: Luka 45).
  - "most points in a season ever" is the season total (Kobe 2005-06);
    "highest scoring team season ever" and "best record in nba history"
    rank single seasons (the 73-9 Warriors) (#822).
  - "most points in lakers history" and "lakers all time leading scorer"
    rank the Lakers' players by total (Kobe) (#823).
  - "closest lakers celtics games", "lakers celtics record": two teams side
    by side read as the first team's games against the second; "closest
    lakers games" sorts by margin (#824).
  - "who eliminated the nuggets" with no year is their latest playoffs (lost
    to Minnesota 2-4 in 2025-26); "who knocked the nuggets out" and "what
    round were the nuggets eliminated" read the same (#825).
  - "greatest scoring season" and "best passing season ever" (#826).
  - "lebron 30 point games with luka" was not wrong: the teammate filter
    works, and in the data LeBron plays for Philadelphia in 2026-27, so this
    season has no such games. With 2025-26 named it answers.

- **Third round (#828 to #831, 2026-12-12)**, from batch 4:
  - A month named with no year is its most recent one: "pistons record
    since january" in December reads January 2026 onward, not 2027. A month
    the loaded data ends inside ends at its last loaded day, as "this month"
    does: "lebron stats in december" is December 1 to 4 (#829).
  - "best players on the warriors" refuses like "best player on the Lakers"
    (documented: no stat named). With a stat it still ranks the team's
    players (#830).
  - "lebron stats in december", "stats this month" and "stats from january
    to march" summarize the window, like "stats this season", instead of
    listing the games (#831).

### Next actions, in order

1. **Product work (B, 2026-12-11): common fan wordings only, fixed by
   shared cause.** Don't chase rare phrasings; a review's "fix first" is a
   wrong answer to an ordinary question.

   Three rounds are done (#810 to #831). Batch 4's wording misses are fixed
   (first run: 3 real wording misses).

   **Stopping rule (B, 2026-12-12, in `ROADMAP.md`):** wording work is done
   when two fresh batches in a row each have at most one real wording miss on
   their first live run (data gaps and case errors don't count). Then:
   re-score the Core-1 ledger (K08), then build the routine data lane.

   Next: add batch 5 (about 30 fresh fan questions), score its first run,
   and fix what it finds by shared cause. Smaller items from the
   third round's reviews:
   - "top players on the lakers" still lists Lakers games (only "best
     players" refuses).
   - "lebron stats this season by game" / "in march by game" summarize; "by
     game" may mean the game list.
   From the second round's reviews (none is a confident
   wrong answer to a common question unless noted):
   - "closest lakers celtics games" with no season says no games when they
     haven't met yet this season; it could reach back to their recent
     meetings, as "lakers vs celtics last 10 games" does.
   - "lakers celtics head to head" and "lakers celtics rivalry" still keep
     only Boston (as before #824).
   - "who led the lakers in scoring last home game" has no window (season
     home averages); "lakers top scorer last night" can pick a date with no
     Lakers game.
   - "highest scoring game in lakers history" lists player games; a fan may
     mean the team's game ("lakers highest scoring game ever" answers that).
   - Per game where a total may be meant: "lebron most points in a season",
     "most threes in a season by a team", and free throws or minutes.
   - "who knocked lebron out" (a player's elimination) and "who has
     eliminated the lakers the most".
   - Parked, needs data not held: quarter points, Finals MVPs, and "vs top
     teams" this season (no 2026-27 standings snapshot). Rarer wordings from
     past reviews are parked in an older checkpoint
     ([360d8458](https://github.com/Bet-Zero/nbatools/blob/360d8458a9acbb5369998af6fb24e0d853b91a70/working/nba-tools-completion-program/README.md)).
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

- Vercel's free plan limits deploys per day; on busy days merges wait up to
  24 hours to go live (hit on 2026-12-08 and twice on 2026-12-09). Upgrading or
  batching merges is B's call.

- Running the branch-cleanup script ([branch-cleanup](branch-cleanup/README.md)).
  Since it was written, real-data request branches `r2-validation/*p806*`
  and `r2-validation/scored-on-team-*` (#806, #807) can also go.

Later, once: turning on the routine data lane, after a
week of shadow runs ([design](routine-data-lane.md)).
