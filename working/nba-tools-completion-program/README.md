# NBA Tools completion program

## Resume checkpoint

**Reset by the owner (B) on 2026-12-06.** The project spent most of its effort
on data paperwork and per-update releases instead of answering more questions.
`AGENTS.md` and `ROADMAP.md` were rewritten around the main job. Start from
current `main`. Previous checkpoint:
[e36ea1b5](https://github.com/Bet-Zero/nbatools/blob/e36ea1b55ffa55f09ee5c6aac92e14a2b9d191bf/working/nba-tools-completion-program/README.md).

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
- **Original Core-1 list:** K08 is 17 answered / 25 open / 4 current
  season. **Corrected 2026-12-12 after a live run:** an earlier note said the
  live site answers the 25 open questions. Nobody had run them, and it was
  wrong. Run on live 2026-12-12: 2 answer and 23 refuse. The 23 come from 3
  software gaps, not data:
  1. Two missing players in one question ("Lakers record with Davis and
     Reaves out", "LeBron stats without Davis and Reaves"): 11 questions,
     refused as multi-player availability.
  2. A one-word name for a player no longer on the team ("Lakers record with
     Davis out", "LeBron 30 point games without Davis"): 11 questions. "Davis"
     doesn't resolve now that he isn't a Laker; "Anthony Davis" does.
  3. A missing player on the opponent's side across two opponents ("Lakers
     record vs Celtics and Knicks without Tatum"): 1 question.

  The ledger's reasons ("needs dated official Davis club membership") predate
  the box-score rule and are out of date. The questions are pinned to 2025-26,
  the season they were written for. None of the 3 gaps is in the query docs
  yet. Rule from here: a checkpoint says "answers" only with a named run behind
  it.
  [Ledger](core1-acceptance-map.json) · [Original list](acceptance-baseline-pr582.md)
- **Question scoreboard** (`make question-scoreboard`, live site), run
  2026-12-12 after #836: **256 of 261 correct**. Original 111: 108 correct.
  Batches 2 to 6 (`sb2_` to `sb6_`): 148 of 150. **Wording work is done**
  under B's stopping rule (`ROADMAP.md`). Two fresh batches in a row each had
  at most one real wording miss on their first live run:
  - **Batch 5:** 29 of 30. The one miss, "kobe highest scoring game", was
    fixed in #835.
  - **Batch 6:** 27 of 30, with no wording misses. All three were right
    answers in another form and were widened with a note.

  From here, a wording is fixed only when a real user's question fails. All 5
  remaining misses are data, not parsing:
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
  and everything through #836 is live.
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

- **Batches 5 and 6 (#833 to #836, 2026-12-12):** B set the stopping rule
  (#833). A player's single best game with no season named ("kobe highest
  scoring game", "curry most threes in a game") now reads his career, like
  "career high" (#835).

### Next actions, in order

1. **Wording work is done (stopping rule met 2026-12-12).** Fix a wording
   only when a real user's question fails, by shared cause. The small
   leftovers from reviews are parked, not queued: "top players on the
   lakers" lists games, "stats ... by game" summarizes, "closest lakers
   celtics games" with no meeting yet this season, "lakers celtics head to
   head", and the other items in the previous checkpoint.
2. **Close the Core-1 list (K08)**, unless B relaxes the "nothing in Core-1 is
   dropped" rule. Fix the 3 gaps above by shared cause, then re-score the
   ledger with expected answers computed from the 2025-26 raw box scores.
3. **Routine data lane** (roadmap milestone 2, [design](routine-data-lane.md)):
   new games arrive daily with automatic checks, keep-last-good and backup;
   B turns it on once. This fixes the "last night" kind of question, which
   the data ending on December 4 blocks. Retire the source packs there.
4. **Alignment pass:** steps 1 to 5 are done ([alignment-pass.md](alignment-pass.md)).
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
