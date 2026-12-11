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
  questions, live site): **108 correct, 2 wrong, 1 refused, 0 errors**,
  re-run 2026-12-11 after #806 (22 also had a number checked against the
  public record). Unchanged since #765: the PRs since then fixed wordings
  the scoreboard doesn't ask. The 3 remaining misses are data, not parsing:
  1. **The data says otherwise (2):** "Bucks with Giannis" (the data has him
     on Miami in 2026-27) and "Nuggets when Jokic doesn't play" (he hasn't
     missed a game this season). Both answers are honest; the cases may need
     re-scoping.
  2. **Data not published yet (1):** "best defensive team this year" says
     defensive rating isn't in the 2026-27 team data (no other stat is
     ranked in its place).
- **Since the last checkpoint (#767 to #804, 2026-12-08 to 12-11):** "show 10 ...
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

### Next actions, in order

1. **Product work: a new batch of fan questions, then the known gaps**,
   shared logic first, and report the scoreboard to B weekly in plain
   English. Known gaps (each found and checked, none fixed yet):
   - Dropped clauses: "with luka" on achievement and stat-bar lists; "sorted
     by date" keeps stat order; player "in a row" counts ("how many straight
     games has lebron scored 30") give his longest run, not the current one;
     "by 20+" with no stat; "compare A and B with <name>"; "last 5 games lebron
     and luka" and "lebron and davis games" (an ambiguous second name) drop
     the second player; "since 2 years ago but not last season" drops the
     "but not"; two players
     in one game whose surname the resolver doesn't know ("love", "smart",
     "young") or split by a number ("lebron 30 points and ad 30 points same
     game") answer for one player; streak filters for opponent quality
     ("vs teams over .500") and coach are dropped; "how many games did the
     knicks play after they lost in a row" and similar side clauses give a
     plain count; "lakers scored 120 opponents 110 points" drops the
     opponents' score; "lakers allowed 110 points 3 times / in 3 straight
     games" reads the Lakers' own points; "or more games / times" and "more
     than curry" after a stat run are dropped; "curry made a three in 5 of
     his last 10 games" drops "5 of"; "a three in overtime / in the series /
     in tie games" and "in games the warriors won" drop the three; "who had 3
     or more 30 point games and 10 rebounds" and "lebron 30 points 3+ times 5+
     assists" drop a clause; "players with at least 3 30 point games in 3
     or more games" (two counts) answers a top 10; "under 30+ points" reads
     30 or more; "lebron 30 points exactly 3 times" (one player) ignores
     "exactly 3"; "how many players had 3 30 point games in a row" drops the
     streak and the count; "how many teams scored 120 in at least 5 games"
     reads 5 as games played, and "scored / allowed 120 points 5 times"
     ignore the count ("allowed" also reads the team's own points); "lebron
     last 5 points games" loses "last 5"; "went for 30", "hung 50", "had
     30 and 10" and "at least 30 against" lose the bar.
   - Wrong reading: "the Nuggets were beaten by the Lakers" (passive) and
     "eliminated / knocked out" drop the first team; "who scored 30 for the
     lakers the most times / at most 3 times", "players with 3 30 point
     games for the lakers" (team last) and "who on the lakers scored 30"
     list the Lakers' team games instead of their players; "most points
     scored on the celtics by tatum" (player after the team) reads his own
     team as the opponent; "who had 30 on the lakers" (no stat word) lists
     team games; "which lakers scored 30 against the celtics" lists team
     games; "since january 2024-25" starts in January 2024; "in the playoffs in the
     2020s" goes to the by-decade board and refuses; "Finals game 7s" ignores
     the round; "over the last year" answers for the current season; "this
     year vs last year" spans past the data; "a year ago today" answers for
     today; "compare lebron 2023-24 to last season" is read as a span;
     "lakers opponents 120 points" and "held opponents to 100 points 40
     rebounds" read the Lakers' own line; "averaging 25 points 8 rebounds"
     filters games instead of using averages; "lebron first 3 30 point
     playoff games / wins" and "of his career" rank by points or summarize;
     "since last season ended" starts a season early; "how many seasons /
     road trips have the lakers won in a row" gives a game count.
   - Missing answers: "highest scoring season ever" and decade wordings don't
     rank per season; "vs top teams" this season says no data (no 2026-27
     standings snapshot); "lakers held teams to 100 points and 40 rebounds"
     refuses (the space-joined wording answers it); "is he averaging 25 points" keeps the game list; "how
     many Finals game MVPs" fails; "who scored the most the last time X
     played Y" gives a season board; "lebron stats when he plays the
     celtics" lists games instead of summarizing; "since the last time ..."
     lists rather than counting games after it; "last time a player scored
     40", "blowouts in 2025-26" (no "biggest"), "opponents 120 points games",
     "teams with a 50 point scorer" and "players with 0 30 point games"
     (players with none) are unrouted; "who scored 30 against the lakers
     at least 3 times", "did anyone score 40 against the lakers", "average
     points scored against the lakers" and "who scored 30 for the lakers
     three times" (count as a word) refuse or are unrouted; league-wide
     "closest games"; "biggest wins over the last 2 years"; "lebron first
     quarter points" returns nothing; "since the All-Star break 2 years ago"
     ignores "2 years ago".
   - Upkeep: a league count with no season stated ("how many players had a
     triple double", "5 triple doubles") says "all time" while counting the
     default season; the
     count sentence leaves out "vs winning teams" (the caveat keeps it); the two ranking-word regexes (natural_query `_RANKING_WORDS`,
     query_service `_RANKED_LIST_WORDS`) have drifted; the off-topic refusal
     ends with a generic "try removing this filter" line.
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
