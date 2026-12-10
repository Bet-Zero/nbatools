# NBA Tools — Query Guide

> **Role: comprehensive query reference.**
> This is the full reference for structured CLI commands and natural query
> patterns. For a shorter quick-start, see
> [quick_query_guide.md](quick_query_guide.md). For the verified shipped
> behavior spec, see [current_state_guide.md](current_state_guide.md).

This guide describes the current shipped query surface of NBA Tools.

It covers:

- structured CLI commands
- natural query patterns
- route types
- examples by use case

---

# 1. Query Layers

NBA Tools currently supports these query layers.

## Leaderboards

Use these to rank single-game or season-level performance.

Structured commands:

- `nbatools-cli query top-player-games`
- `nbatools-cli query top-team-games`
- `nbatools-cli query season-leaders`
- `nbatools-cli query season-team-leaders`

Natural examples:

- `top scorers this season`
- `highest ts% among players`
- `most 30 point games`
- `best offensive teams`
- `teams with best efg%`
- `teams with most threes`
- `fewest points allowed per game` (team stat alias → opponent_pts_per_game)
- `gave up the fewest points per game`
- `teams allowing the fewest points`
- `most points allowed per game`
- `opponent PPG leaders` (points allowed / opponent points, not defensive rating)
- `best 3 point percentage` (stat alias → fg3_pct)
- `best field goal percentage` (stat alias → fg_pct)
- `team ft%` (stat alias → ft_pct)
- `What teams have the best net rating this year?`
- `What team has the highest offensive rating this season?`
- `best defensive rating teams this season`
- `fastest pace teams this season`
- `Which centers have the most rebounds this season?` (position-filtered leaderboard)
- `What players have the best field goal percentage among guards?` (position-filtered leaderboard)
- `guard scoring leaders this season` (position-filtered leaderboard)
- `forwards FG% leaders this season` (position-filtered leaderboard)
- `personal fouls leaders this season` / `PF leaders this season` (basic box-score total leaderboard)
- `Who played the most minutes this season?` (basic box-score total leaderboard)
- `3PA leaders this season` (basic box-score total leaderboard)

Basic box-score volume leaderboards for `pf`, `minutes`, `fgm`, `fga`,
`fg3a`, `ftm`, and `fta` rank totals. Existing per-game leaderboards such as
points per game continue to use the existing per-game semantics.

Unsupported leaderboard boundaries currently return `no_result` /
`filter_not_supported` rather than broad fallback leaderboards:

- fouls-drawn leaderboards, such as `players best at drawing fouls`
- team bench scoring, such as `Celtics bench scoring this season`
- date-windowed, season-range, opponent, home/away, or wins/losses variants of
  single-team advanced metrics

Rookie and sophomore leaderboards execute when roster-experience coverage is
available. League-wide starter and bench leaderboards execute when every
requested player-game has trusted role coverage. Missing or untrusted coverage
returns an explicit refusal instead of a partial ranking.

An unqualified, single-season advanced team query such as
`Warriors net rating this season` is supported through the complete team
leaderboard and rank. The filtered variants listed above remain outside the
current boundary.

## Finders

Use these to return filtered game rows.

Structured commands:

- `nbatools-cli query player-game-finder`
- `nbatools-cli query game-finder`

Natural examples:

- `Jokic under 20 points`
- `Jokic between 20 and 30 points`
- `Jokic games with 30 points and 10 assists`
- `Celtics games with 120+ points and 15+ threes`
- `Celtics wins vs Bucks over 120 points`
- `Knicks record when they allow fewer than 110 points` (points allowed → opponent points)
- `Cade Cunningham season high` (routes to top single games)
- `highest scoring games this season` (routes to top_player_games, not ppg leaderboard)
- `most assists in a game this season` (routes to top_player_games, not assist-per-game leaders)

**No season named (owner decision, 2026-12-07).** A player's games with a stat
bar and no season, dates or last-N window (`Kobe games with 80+ points`,
`times Giannis scored 50`) search the current season first. When it has no
such game, every season since 1996-97 is searched, and a note says so. A
named season, `this season`, `since 2020` or `last 10` keeps its own scope. Playoff wording
falls back to every playoffs season. OR questions (`40 points or 15 assists`)
do not fall back yet.
A bare achievement (`Jokic triple doubles`, `LeBron double doubles`) is
the same kind of game list; it no longer asks for more wording.

**What kind of answer (2026-12-08).** A player's stat with no bar over a
time frame (`LeBron points this season`, `Giannis rebounds last 5`, `how many
points is Shai averaging`) is his average; the summary keeps the game log.
List or count wording, a stat bar (`is he averaging 25 points` keeps its
game-list route; average against a bar is not answered yet), ranking words (`most points this season`, `max`,
`biggest`), a `game(s)` noun (`worst turnover games`) or a quarter or half
keeps it a game list. A team's `last N` with no stat, bar,
opponent, summary wording, wins/losses only, yes/no or "who/what" wording
(`Lakers last 10 games`), and `how are the Knicks
doing`, is the team's record with its game log.

**Two players named (2026-12-08).** `compare A and B`, `A vs B` and `who's
better, A or B` compare both players. If one side names no single player
(`jordan`, `brown`), the answer refuses and lists who it could be; it never
answers for the other player alone. `who's better ... A or B` is a
comparison, not an OR question. A game list for two players (`LeBron and Luka
games`, also with a count: `3 LeBron and Luka games`) refuses rather than
listing one player's games. So does two players reaching a bar in the same
game (`LeBron and AD both scored 30`, `Jokic and Murray both scored 30`, `LeBron
scored 30 and AD scored 30`, `... each`, `... in the same game`); one player's two
conditions (`LeBron had both 30 points and
10 rebounds`) are answered.

**Team records from plain wording (2026-12-08).** `Lakers vs Clippers all
time` is the two teams' head-to-head record (stat, ranking or `games`
wording keeps the side-by-side comparison). `Bucks with Giannis this season`
is the team's record with him playing, and `how do the Nuggets do when Jokic
doesn't play` the record without him. `Nuggets 2023 playoff run` is the
team's record in that postseason. `who won the 2016 Finals` is the title
question, like `who won the 2016 title`.

**Reading names, seasons and slang (2026-12-08).** `what did LeBron average
in 2019-20` reads LeBron (question words are not a misspelt name). `2015 16`
is the 2015-16 season unless a stat or bar follows (`2019 20 points` is
20-point games). `the bubble season` is 2019-20. `30 piece`, `50 bomb` and
`40 burger` are points bars (`30+ piece`, `thirty piece` too); `10 boards`,
`10 dimes` and `3 swipes` are rebounds, assists and steals bars, `made a
three` / `with a 3` is at least one three (`how many consecutive games has
Curry made a three`), so `LeBron 30
piece and 10 boards` keeps both. A run of bars joined by spaces (`LeBron 30
points 10 rebounds`, `Jokic 20 points 10 rebounds 10 assists 2024-25`) is the
list `with 30 points and 10 rebounds`; with a bound word (`under`, `exactly`,
`or fewer`) the list reader reads it as before. After `allowed`, `gave up`,
`conceded`, `surrendered` or `held teams to`, the run is the opponents' line
(`Lakers allowed 110 points 45 rebounds` is `allowed 110 points and 45
rebounds`); with a trailing cap (`40 rebounds or fewer`) it reads as before. A player's games or averages against a named
team with no season (`Luka games vs the Celtics`, `Luka stats vs the
Celtics`) follow "this season, else all", like a stat bar. `<player> stats vs
<team>` gives his averages against that team (like `averages vs`); `games
vs`, a bar, `how many`, `show me`, an order (`sorted by points`, `top 3`) or
one game (`last meeting`) keep the game list.

**Best single seasons (2026-12-08).** A player's per-game "in a season"
board (`highest points per game in a season since 1997`) ranks seasons with
at least half the most games, as team boards do, so a season in progress or
an injury-short season doesn't top it; the answer says what was left out.
Totals (`most total points in a season`), counts (`most 40-point games in a
season`), a stated games minimum, date windows and playoffs keep every season.

**Off-topic questions and team ratings (2026-12-08).** A question about a
city's food, weather, hotels and the like, with nothing about basketball
(`best pizza in boston`, `weather in miami`), is refused instead of answered
with that team's games; a city with any basketball word keeps its answer.
A whole question like `best defensive team this year` or `who was the worst
offensive team in 2024-25` ranks the rating like the plural form; `Celtics vs
the best defensive team` is a different question and is unchanged. When a
season's team ratings file has no such rating, the board says so; it doesn't
rank points allowed in its place.

**Shared last names in a comparison (2026-12-08).** In `compare A and B` or
`who's better A or B`, a bare `Jordan` is Michael Jordan (`compare lebron and
jordan`, even though DeAndre Jordan was LeBron's teammate). Any other one-word
last name beside a named player reads as his only teammate of that name in any
season (`who's better tatum or brown` is Jaylen Brown). Otherwise the answer
lists the candidates and asks for the full name. Outside those two forms, or
with any with/without wording (`compare tatum with brown`, `jordan stats`),
nothing changes.

**Comparisons with no season (2026-12-08).** `compare lebron and jordan`
compares this season unless one player has no game in it; then it compares
their careers (since 1996-97), and a note says so. Only a plain comparison
widens: an opponent, home/away, wins/losses, a stat bar or head to head keeps
the season.

**Long game lists (2026-12-08).** One player's or team's plain game list over
one season shows every match (`Westbrook triple doubles in 2016-17`: all 42),
and a last-N window shows all of it (`last 30 games with 20 points`: 30). A
list over several seasons, including one widened to every season because none
matched this season, and a league-wide list (`games with 20 points in
2025-26`) show the 25 most recent unless a number is asked, and say so (`25
most recent of N matching games shown`, or `25 of N matching games shown` for
a list in stat order). A bound (`at least 20 points`) is not a ranking.
Ranked asks (`biggest win`, `top 5 games`, `worst shooting games`) show their
top games without the note. With no team named, `biggest wins in 2021-22`,
`biggest losses`, `5 biggest blowouts` and `biggest road wins` rank every
team's games, each game once (the winner's side for wins, the loser's for
losses): this season when no season is named, every season for `of all
time`, `ever` or `in NBA history`. A clause the list can't apply (`biggest
wins by rookies`, `last year`) is not answered. `how many` wording gives the full count. A number of
games to show is kept (`show 10 LeBron games with 20 points`: 10;
`show 10 LeBron games`: his 10 most recent); a number before a stat is a bar
(`show 30 point games`). `with stats`, `with the box scores` or `with
numbers` asks for the numbers every list already shows, not for a teammate
(`LeBron last 10 games with stats`: his last 10 games).

**Last time (2026-12-09).** `last time LeBron scored 20` (with or without
"the"), `when was the last time the Lakers played the Celtics`, `last time
the Lakers beat the Celtics` and `when did the Lakers last lose to the
Celtics` give the single most recent game. `played`, `faced` or `play` before
a team names the opponent (`Lakers record when playing the Celtics`).
`first time Kobe scored 80`, `LeBron's first triple double`, `when did the
Lakers first score 150` and `the Lakers' first win against the Celtics` give
the earliest such game, from every season unless a season is named.
`LeBron's first 3 30 point games` gives the earliest three the same way (`top
3` ranks them, and `first 3 games with 30 points` keeps its old reading).
`first win of the season` (or `of the playoffs`) stays in the latest season.
A span (`since 2024-25`, `from 2016-17 to 2017-18`, `in the last 2 seasons`)
gives the one game from those seasons, not a summary of them; `last time
LeBron scored 40 since last season` searches last season and this one.
When every season is searched, the answer notes the data starts in 1996-97.

**Seasons ago (2026-12-09).** `Lakers record 2 years ago`, `LeBron stats three
seasons ago` and `a year ago` count back from the current season, as `last
season` does. `last year` is the season before this one; `over the last year`
is unchanged, and `his last year` is not read as last season. `since 2 years
ago` and `since last year` run from that season through this one; `from 3 years
ago to last year` is a span. `a year ago today` is not read as a season.

## Summaries

Use these to aggregate filtered results.

Structured commands:

- `nbatools-cli query player-game-summary`
- `nbatools-cli query game-summary`

Natural examples:

- `Jokic recent form`
- `Celtics last 15 games summary`
- `Jokic summary vs Lakers`
- `Anthony Edwards last 10 games summary`
- `KD TS% vs top defenses` (uses the `top-10 defenses` opponent-quality bucket)
- `Curry last 20 games from three` (last-N summary with made-threes stat context)
- `LeBron stats vs Kevin Durant` (player-vs-player as opponent filter)
- `Jokic averages against Stephen Curry`

## Comparisons

Use these to compare players or teams over a selected sample.

Structured commands:

- `nbatools-cli query player-compare`
- `nbatools-cli query team-compare`

Natural examples:

- `Jokic vs Embiid recent form`
- `LeBron James vs Kevin Durant comparison`
- `Compare LeBron James and Kevin Durant`
- `How do LeBron James and Kevin Durant compare this season?`
- `Kobe vs LeBron playoffs in 2008-09`
- `Celtics vs Bucks from 2021-22 to 2023-24`

Bare player-vs-player phrasing such as `LeBron vs KD` is ambiguous in V1 and
returns `no_result` / `ambiguous_query`. Add comparison wording, recent-form
wording, `head-to-head`, `stats`, or `game log` to choose a supported intent.

## Splits

Use these for home/away or wins/losses breakdowns.

Natural examples:

- `Jokic home vs away in 2025-26`
- `Jokic home away split last 20 games`
- `Celtics wins vs losses`
- `How does Anthony Edwards shoot in wins versus losses?`

## Streaks

Streaks are currently exposed through natural queries.

Natural examples:

- `Jokic 5 straight games with 20+ points`
- `Jokic longest streak of 30 point games`
- `Jokic longest triple-double streak`
- `longest Lakers winning streak`
- `Celtics 5 straight games scoring 120+`

`how many games in a row have the Lakers won` (or `lost`, `... home games ...`)
gives the current streak, as `Lakers current winning streak` does (2026-12-09).
A named past season, `did`, `all time` or a stat run (`how many straight 30
point games has LeBron had`) gives the longest run.

---

# 2. Structured CLI Examples

## top-player-games

    nbatools-cli query top-player-games --season 2005-06 --stat pts --limit 10
    nbatools-cli query top-player-games --season 2025-26 --stat ast --limit 10
    nbatools-cli query top-player-games --season 2025-26 --stat reb --limit 10

## top-team-games

    nbatools-cli query top-team-games --season 2015-16 --stat fg3m --limit 10

## season-leaders

    nbatools-cli query season-leaders --season 2025-26 --stat pts --limit 10 --min-games 20
    nbatools-cli query season-leaders --season 2025-26 --stat ts_pct --limit 10 --min-games 20
    nbatools-cli query season-leaders --season 2025-26 --stat "30 point games" --limit 10

## season-team-leaders

    nbatools-cli query season-team-leaders --season 2025-26 --stat pts --limit 10
    nbatools-cli query season-team-leaders --season 2025-26 --stat efg_pct --limit 10
    nbatools-cli query season-team-leaders --season 2025-26 --stat fg3m --limit 10

## player-game-finder

    nbatools-cli query player-game-finder --season 2005-06 --player "Kobe Bryant" --stat pts --min-value 40 --sort-by stat
    nbatools-cli query player-game-finder --season 2025-26 --player "Nikola Jokić" --opponent LAL
    nbatools-cli query player-game-finder --season 2025-26 --player "LeBron James" --away-only --wins-only

## game-finder

    nbatools-cli query game-finder --season 2025-26 --team BOS --home-only --wins-only
    nbatools-cli query game-finder --season 2025-26 --team LAL --stat pts --min-value 120 --sort-by stat

## player-game-summary

    nbatools-cli query player-game-summary --season 2005-06 --player "Kobe Bryant" --stat pts --min-value 40
    nbatools-cli query player-game-summary --season 2025-26 --player "Nikola Jokić" --opponent LAL

## game-summary

    nbatools-cli query game-summary --season 2025-26 --team BOS --home-only --wins-only
    nbatools-cli query game-summary --start-season 2021-22 --end-season 2023-24 --team BOS

---

# 3. Natural Query Patterns

## Leaderboards

- `top scorers this season`
- `highest ts% among players`
- `most 30 point games`
- `best offensive teams`
- `teams with best efg%`
- `teams with best ts%`
- `teams with most threes`
- `fewest points allowed per game`
- `gave up the fewest points per game`
- `teams allowing the fewest points`
- `most points allowed per game`
- `opponent PPG leaders`
- `best 3 point percentage`
- `best field goal percentage`
- `PF leaders this season`
- `3PA leaders this season`
- `Who played the most minutes this season?`
- `team fg%`

## Matchups and head-to-head

- `Jokic vs Lakers`
- `Jokic last 10 vs Lakers`
- `Jokic summary vs Lakers`
- `Embiid head-to-head vs Jokic`
- `Jokic h2h vs Embiid`
- `Lakers head-to-head vs Celtics`
- `Celtics h2h vs Bucks home`
- `LeBron stats vs Kevin Durant` (player-vs-player as opponent filter)
- `Jokic averages against Stephen Curry`
- `LeBron James vs Kevin Durant comparison` (player comparison)

## Player name typo boundary

V1 does not ship fuzzy player typo correction. Exact aliases and intentional
shorthand such as `durant`, `steph`, and `LeBron` remain supported. Misspelled
fragments such as `Kevn Durant` or `Stephn Curry` return `no_result` /
`filter_not_supported` with
`metadata.unsupported_filters=["unresolved_player"]` instead of silently
correcting through a last-name or nickname alias. Intentional fuzzy correction
is deferred to V2.

## Awards boundary

Awards and award-winner phrasing such as `who won MVP this season`,
`MVP winner this season`, and `nba award winners this season` is outside the
current stats query contract. These queries return `no_result` /
`filter_not_supported` with `metadata.unsupported_filters=["award_query"]`
instead of inferring winners from stat leaderboards.

## Player availability team records

- `Lakers record without LeBron`
- `Warriors wins without Stephen Curry`
- `Celtics summary without Jaylen Brown`
- `Lakers record with Luka`
- `Lakers record w/ Luka`
- `Lakers record with Austin Reaves`
- `How many games did the Lakers win with Reaves available?`

Single-player whole-game presence and absence filters return the team record
for games where that player did or did not play for the team, read from the box
scores (see "Who played" below). Two named teammates can share a participation
condition: `Lakers record vs Celtics with LeBron James and Anthony Davis both
out in 2023-24` keeps the games neither played. With a named opponent, a player
is read on the side he played for: `Lakers record vs Celtics without Tatum`
means games Tatum didn't play for Boston. `not playing` and `DNP` express the same whole-game
condition; `both playing` requires positive minutes for both. A primary-subject
stat bound can accompany the pair, such as Reaves games with at least20 points
without LeBron and Davis. Mixed with/without conditions and OR conditions remain
unfinished.

### Who played (owner decision, 2026-12-06)

- **Box scores are proof.** A team's box score for a game is complete when its
  players' totals match the team's totals for that game. In a complete box
  score, a player who isn't listed did not play for that team in that game.
- **A player's team on a date** is the team he played for in his nearest game
  before and nearest game after that date. If they agree, that is his team. If
  they differ (around a trade) or one side has no game, that stretch is unknown
  unless an official transaction date settles it, and the answer says so.
- "Team record **without** X" means the team's games in which X did not play
  for that team. "Games X **missed**" or "with X **out**" means games he didn't
  play while on that team. If he was never on the team that season, the answer
  says so plainly and gives the team's record (for example, "Anthony Davis
  didn't play for the Lakers in 2025-26; the Lakers went W–L").
- Not playing says nothing about why. Answers don't claim injury, rest or
  suspension without status data.

This definition replaces the earlier rule that a missing box-score row could
not show a player didn't play. Team records (`Lakers record without X`, `with X
out`, `when X doesn't play`, and over a team's last N games such as `Lakers
record in their last 4 games vs Boston with Davis and without LeBron`) use it
for every team; a box score counts as
complete when its players' points add up to the team's. A game that is unknown
(an incomplete box score, or a stretch where the player's team is unknown) is
left out and the answer says how many. Player stats with or without a teammate
(`LeBron stats without Davis`) and games a player missed (`How many games did
Jimmy Butler miss in 2025-26?`) use it too: missed games are counted on every
team he was on, by his nearest games before and after in any season type,
so a season he sat out while on the team still counts.
Played checks in a team's last N games (`Did Tatum play in the Lakers' last
game against Boston?`, `did LeBron play in the Lakers' last game`) use it too,
read on the side the player played for. Box-score minutes are stored rounded
to the minute, so a minutes bound (`play at least 25 minutes`) is answered from
the box score only when every time the stored minute could stand for agrees;
otherwise the official report's exact MM:SS settles it, and with neither the
answer says the time is unknown. A player listed with 0 minutes counts as
playing only when that report shows time for him on the same team.
Reported-reason questions (`Lakers record when Davis rests`) read which games
he missed while on the team from the box scores too; only the reason (Rest or
another reported reason) comes from the official reports. A missed game with
no reported reason, or a game left out as unknown, means no Rest total is
given.

## Team records

An opponent clause can precede the question: `Against Miami, what was New
York's away record in each of 2023-24 and 2025-26?` keeps New York as the
subject, Miami as the opponent and only the two named seasons. The verb
`was` does not add Washington to that sample. Explicit Washington population
questions such as `Which WAS player had the highest PPG in 2023-24?` retain
their team filter.

- `Lakers road record last season` (`last season` resolves to `2024-25` when the latest regular season is `2025-26`)
- `How did the Lakers do on the road last season?`
- `Lakers 2024-25 road record`
- `Celtics road record since January 1`
- `Celtics record against playoff teams`
- `Thunder record vs top 10 teams`
- `Bucks record against losing teams`
- `Mavericks record against West playoff teams`
- `Celtics record against the East this season`
- `Celtics record vs Atlantic Division`
- `Lakers record against Western Conference teams`
- `Lakers record against Pacific Division`
- `record against Northwest Division teams`
- `best record against Atlantic Division teams`
- `team records vs Pacific Division`
- `Lakers road record against West last season`
- `Knicks record against Eastern Conference teams since January 1`

Opponent-conference team-record filters, named-team opponent-division
team-record filters, and no-subject opponent-division team-record leaderboards
are supported for trusted current-era regular-season coverage (`2024-25` and
`2025-26`). Conference phrases include `against the East`, `against East
teams`, `against Eastern Conference teams`, `vs the West`, `vs West teams`, and
`versus Western Conference opponents`. Division phrases include `vs Atlantic
Division`, `against Pacific Division`, `vs Central Division`, and
`against Northwest Division teams`.

Missing/untrusted seasons and geography phrases such as `east coast teams`
remain unsupported and return `no_result` / `filter_not_supported` instead of
broad full-season records. The resolved conference list keeps all 15 conference
members and the resolved division list keeps all five division members,
including the subject team when applicable; this has no effect because teams do
not play themselves. No-subject division record phrases such as `record against
Northwest Division teams` execute as filtered `team_record_leaderboard` results.
Mixed conference-plus-division phrasing such as `Lakers record against Western
Conference Pacific Division teams` does not return a
broader conference-only or division-only answer. Playoff division record
phrasing remains unsupported.

## Playoff history and rounds

- `Lakers playoff history`
- `Heat vs Knicks playoff history`
- `Heat Knicks playoff series record`
- `Lakers Celtics playoff matchup history`
- `Lakers playoff series record vs Celtics`
- `Lakers Finals appearances`
- `most Finals appearances since 1980`
- `best Finals record since 1980`
- `best second-round record since 2010`

Adjacent team names are only treated as a matchup in explicit playoff
series/history contexts. Single-team round records retain the requested round
and report labeled game and completed-series records over the covered span.
An explicit series-record question answers the aggregate series record first;
playoff appearances count distinct seasons, not games or series. Play-in games
are excluded.

**Series won (2026-12-08).** `how many times have the Warriors beaten the Cavs
in the Finals` counts series, not games: it is the two teams' playoff history,
each season's series with its winner (`series_winner`), and each team's
`series_won` (Golden State 3, Cleveland 1). A series still going in the data
has no winner yet. `how many Finals games have the Warriors beaten the Cavs`
stays a game count, and so does a question with a game condition (`at home`,
`scoring 120+`, `in a row`, `without LeBron`). A pair that never met at that
stage counts 0. `by round` gives each round's series won.
`how many Finals games ...` counts games in the Finals across every playoff
season (`how many Finals games has LeBron played`: 55); `how many Finals has
LeBron won` is about series and is not answered as a game count.

Team titles count completed Finals series won within the requested scope.
`Lakers titles from 2000 to 2002` means titles won in those calendar years
(seasons1999-00 through2001-02); explicit season ranges keep their season
bounds. Franchise history follows the permanent team ID and discloses historical
identities, such as Seattle in a Thunder appearance count. These team title
counts do not establish an official player-ring roster.

## Season-high / best-game queries

- `Cade Cunningham season high`
- `LeBron best game this season`
- `highest scoring games this season` (routes to top_player_games)
- `most assists in a game this season` (routes to top_player_games)
- `single-game rebound leaders this season` (routes to top_player_games)

## Distinct count queries

- `how many players scored 40 points this season`
- `number of players with 10 assists this season`

## Date-aware queries

- `top scorers in March`
- `teams with best efg% in March`
- `top scorers since January`
- `Celtics road record since January 1`
- `Jokic since All-Star break`
- `top scorers since All-Star break`

Rolling or date-window team advanced-rating requests such as `best offensive
teams since January`, `best offensive teams since All-Star break`, and `best
defense recently` are recognized but are not execution-backed. They return
`no_result` / `filter_not_supported` instead of substituting team points or a
full-season advanced leaderboard.

## Streaks

- `Jokic 5 straight games with 20+ points`
- `Jokic longest streak of 30 point games`
- `Jokic consecutive games with a made three`
- `Jokic longest triple-double streak`
- `longest Lakers winning streak`
- `longest Bucks streak with 15+ threes`
- `Thunder consecutive games with 110+ points`
- `Celtics 5 straight games scoring 120+`

## Rolling stretches

- `hottest 3-game scoring stretch this year`
- `Jokic best 5-game rebounding stretch this season`
- `Booker hottest 4-game scoring stretch`

Team rolling-stretch leaderboards, such as `best 5-game team scoring stretch`,
are not currently supported. They return `no_result` / `filter_not_supported`
until a team rolling-stretch route and result contract exist.

## Splits

- `Jokic home vs away in 2025-26`
- `Jokic home away split last 20 games`
- `Celtics wins vs losses`

---

# 4. Boolean Query Support

## Threshold language

Supported:

- `over`
- `under`
- `between`

Examples:

- `Jokic over 25 points`
- `Jokic under 20 points`
- `Jokic between 20 and 30 points`
- `Knicks record when they allow fewer than 110 points` (uses opponent points / points allowed)
- `Lakers record when they held teams under 100` (uses opponent points / points allowed)
- `Lakers record when they held opponents under 100`
- `Boston record when Tatum shoots under 40%` (uses FG% on the 0.xx scale)
- `Warriors record when Curry shoots over 40% from three` (uses 3PT% on the 0.xx scale)
- `What was Jokic's record in games with a triple-double?`

## Multi-condition chaining

Supported:

- `and`
- `or`
- parentheses

Examples:

- `Jokic over 25 points and over 10 rebounds`
- `Jokic over 30 points or over 12 assists`
- `Jokic (over 25 points and over 10 rebounds) or over 15 assists`

## Current grouped boolean coverage

Grouped boolean logic currently works across:

- player finder queries
- team finder queries
- player summaries
- team summaries
- player split summaries
- team split summaries

Examples:

- `Jokic (over 25 points and over 10 rebounds) or over 15 assists`
- `Celtics (over 120 points and over 15 threes) or under 10 turnovers`
- `Jokic home vs away (over 25 points and over 10 rebounds) or over 15 assists`

Not currently documented as supported for:

- player comparisons
- team comparisons

---

# 5. Date and Window Support

Natural queries currently support:

- explicit season
- season range
- `last N games`
- `in <month>`
- `since <month>`
- `last <N> days`
- `since All-Star break`

Examples:

- `Jokic recent form`
- `Jokic last 8 games summary`
- `top scorers in March`
- `top scorers since January`
- `Celtics road record since January 1`
- `Jokic since All-Star break`

Date-window support is route and metric specific; it does not include rolling
or date-window team advanced-rating leaderboards.

---

# 6. Metrics

## Common natural-query stats

- points / pts
- rebounds / reb
- assists / ast
- steals / stl
- blocks / blk
- threes / fg3m
- turnovers / tov

## Advanced metrics shown in summaries / comparisons / splits

- eFG%
- TS%
- USG%
- AST%
- REB%

USG%, AST%, and REB% are recomputed from the filtered player sample.

---

# 7. Exports

Natural query exports:
nbatools-cli ask "Jokic recent form" --txt outputs/jokic_recent.txt
nbatools-cli ask "top scorers in March" --csv outputs/top_scorers_march.csv
nbatools-cli ask "Jokic vs Embiid recent form" --json outputs/jokic_embiid_recent.json

Structured query exports:
nbatools-cli query player-game-summary --player "Nikola Jokić" --season 2025-26 --json outputs/player_summary.json

---

# 8. Current Tested State

The suite covers parser, routing, engine, result-contract, API, CLI, frontend,
and Raw QA behavior. Use the test runner's collection output when an exact
current count is needed.
