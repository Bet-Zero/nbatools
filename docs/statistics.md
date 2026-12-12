# Basketball statistics and evidence

## Capabilities and data coverage

The earlier product returned filtered game logs, counts of games and distinct people
or teams, totals, averages, comparisons, splits, records, rankings, milestones, streaks,
rolling stretches and playoff history. Some combinations required specific sources.
The [product roadmap](product.md) calls for these operations to compose across subjects
and contexts. Structured player games are available for points, rebounds and assists.

The [December backup](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-47599250351)
contains generation `qualified-current-core-2026-v2-20261205`. This is a reproducible
snapshot. Check the active manifest and [data guide](data.md) for current coverage.

| Evidence in that snapshot | What it can establish |
| --- | --- |
| 1996–97 through 2025–26, regular season and playoffs | Game, player and team box scores and season advanced files. Standings cover regular seasons. |
| 2024–25 and 2025–26 | Additional period, starter and schedule context files. Check each requested window, game and trust flag. |
| 2026–27 regular season | 327 distinct final games through December 4, 2026. Schedule and partial participation evidence exist. Current ratings and rookie eligibility require further sources. |
| Official participation and absence reports | Coverage varies by game, team and player. A verified appearance does not establish everyone else's status. |
| Clutch, lineup and on/off | Earlier software supported these with trusted event, unit or on/off data. This backup lacks broad coverage for them. |

## Whose games count?

Use player, team and game IDs. Keep leading zeros on game IDs. Names, accents and
aliases help find candidates. Clarify collisions. Use season-specific branding and
alignment, including the 2004–05 realignment. Group Seattle and Oklahoma City by
franchise, and disclose the earlier name. Distinguish Charlotte's history from New
Orleans even when both used the Hornets name.

- A player appearance, team game and league game have different counting units.
  Count each league game once. Attach points allowed to the opponent. A head-to-head
  sample requires shared games on opposing sides. A comparison can use separate samples.
- Keep seasons, regular season and playoffs explicit. A lone ending year such as
  2024 means 2023–24. The bubble season was 2019–20. Titles by calendar year use
  the year the Finals ended. Exclude play-ins. Count playoff appearances by distinct
  season, series wins by completed series and titles by completed Finals wins.
  Respect historical series lengths. Team titles alone cannot establish player rings.
- Apply comparisons to unrounded values. “Over 30” excludes 30, “30+” includes it.
  Preserve parentheses and the owner of each condition. A row satisfying both sides
  of an OR counts once. A missing value cannot qualify as zero.
- Order by date and game ID. Establish the requested context before taking a window.
  Check “in his last ten” within those appearances. For “last ten qualifying games”
  filter first. A team's last ten can include games a named player missed.
- A failed or unknown condition breaks a streak. Count maximal consecutive runs.
  A current run reaches the latest eligible game. For equally long runs the earlier
  product preferred the more recent one. A rolling stretch uses adjacent games.
  Compare team stretches within one season. Ranked non-overlapping stretches
  discard lower-ranked windows sharing games with a higher-ranked selection.
  Pregame features can only use earlier games. Rest counts intervening days.

## Participation decisions

The owner's December 6, 2026 rule uses a team's complete box score as evidence.
The team's listed player points must reconcile to its score. An unlisted player
then did not play for that side. Resolve rounded zero minutes with an official
same-team report. Use exact time when rounding could change a threshold result.
Leave unknown games out and disclose how many. A listed whole-second report may
prove a short appearance without qualifying as a scorer's exact clock. The game
log shows that evidence separately as `appearance_seconds`. Named players are
listed on the requested side with their actual playing team when known, including
an opposing appearance during a “without” game. When no roster date is verified,
`context_only` distinguishes the team's comparison record from a missed-game count.

“Without X” covers team games X did not play for that team. If X never played for
the team that season, state that and give the full record. “Missed” and “out”
also require membership on that date. Use the nearest earlier and later appearances
across seasons and competitions. If either is missing or the teams differ, require
official transaction evidence or leave membership unknown. Evaluate each player
on the correct side of the matchup. Whole-game presence cannot establish shared
court time, rest, injury or suspension. A reported-reason total needs complete
reason evidence for the relevant absences.

## Calculation reference

Use totals over the selected games. Recompute each subgroup separately. Retain
precision until display. A missing required input or zero denominator makes the
rate unknown. Shooting fractions such as 0.40 display as 40%. Advanced figures
below already use percentage points. Normalize source units once. Source period files
may store zero for 0/0. Game and period readers leave such shooting rates undefined.
Use totals of makes and attempts when combining games, including zero-attempt games.

| Measure | Calculation |
| --- | --- |
| Per game, win fraction | Total / eligible games, wins / decided games |
| FG, 3P, FT | Total makes / total attempts for that shot type |
| Effective FG | (FGM + 0.5 × 3PM) / FGA |
| True shooting | PTS / (2 × (FGA + 0.44 × FTA)) |
| Usage % | 100 × player actions / (minute share × team actions) |
| Assist % | 100 × AST / (minute share × team FGM − player FGM) |
| Rebound % | 100 × REB / (minute share × (team REB + opponent REB)) |
| Turnover % | 100 × TOV / player actions |
| Game Score | PTS + 0.4 FGM − 0.7 FGA − 0.4 (FTA − FTM) + 0.7 OREB + 0.3 DREB + STL + 0.7 AST + 0.7 BLK − 0.4 PF − TOV |
| Double-double, triple-double | Reach ten in at least two or three of points, rebounds, assists, steals and blocks |
| Final margin | Team points − opponent points. Absolute margins of at most 3 are one possession, at most 5 are close, and 15 or more are blowouts. |
| Clutch | Trusted fourth-quarter or overtime events with at most five minutes left and a score gap of at most five points |

Actions are FGA + 0.44 × FTA + TOV. Minute share is player minutes / (team
minutes / 5). Match team and opponent totals to the player's selected games.
Use five times the verified elapsed game clock for team minutes in player rates,
team-minute measures and filters on either side. Without a verified game clock
we expose the reported team box total and label its basis. It can include rounding
from the individual player logs. A period has its own box and clock.
The current player log retains deciseconds. Before using them for a minute boundary,
verify that both sides sum to five times the independently observed duration. Keep
a separate scorer clock when available. A zero entry still needs participation evidence.

A rate in a game condition, high or low uses that game's inputs. A grouped rate
uses the sums for the selected games, even when the same rate helped select them.
Player usage, assist, rebound and turnover filters take percentage points. Shooting
and win-rate filters take fractions. Team and opponent rating filters require game
possessions. Neither a comparison nor its negation matches an undefined rate.
An unknown input stays unknown until another condition settles the result.

Offensive and defensive ratings are points scored and allowed per 100 possessions.
Net rating is their difference before rounding. Pace measures possessions per 48
minutes. Use the qualified source basis and time span for each. Points allowed per
game cannot substitute for defensive rating.

## Defaults worth preserving

These are historical product choices. State any applied defaults and honor explicit scope.

- A player's stat over a time span defaults to an average with supporting games.
  A team's plain recent games default to a record with its log. Recent form used
  ten games. A bare comparison of two resolved players used this season, widening
  to covered careers if either had no game and no additional filters were given.
- A player's unscoped threshold or opponent search started this season. With no
  matches it searched the same competition since 1996–97 and disclosed the change.
  Never expand an explicit window. Show the full matching count even if the displayed
  list is limited. Career and all-time claims must disclose the historical cutoff.
- Rank totals, per-game figures and single performances separately. Disclose tie
  handling and minimums. Historical player shooting boards generally required
  200 field goal, 100 three-point or 50 free throw attempts per regular season,
  scaled down for small samples. A named attempt floor took priority. Best-season
  per-game comparisons generally required half the largest games sample. Avoid
  assuming 82 games in a shortened season.
- The former “winning teams” filter included .500. “Over .500” excluded it.
  Standings used the selected season's latest snapshot. Historical “playoff teams”
  used the conference top ten, which includes play-in contenders. Use actual
  postseason participation when a question asks who made the playoffs.

## Independent examples

The [source tests](../tests/statistics/test_verified_facts.py) use raw rows and
[small extracts](../tests/fixtures/verified/). The 2023–24 Jokić sample projects
his regular-season player rows from the backup. He exceeded 30 points in 26 games,
11 at home. Four of his last ten games reached 30, totaling 151 points. His last
ten qualifying games totaled 349. The two Lakers–Celtics meetings preserve report
hashes for LeBron James and Anthony Davis. They establish only those two games.

The examples draw on the [original project](https://github.com/Bet-Zero/nbatools/tree/d4a07e389befaec1baa4489c1a63a76803dd8e51)
question scoreboard, verified outliers, raw answer checks, filter comparisons and
independent source calculations. They include Denver's 24–10 record in Jokić
triple-doubles in 2025–26 and two Maxi Kleber appearances of one and nine seconds
that round to zero. Keep verified extremes, including Bam Adebayo's 83 points
in game `0022500938`. Synthetic rows are for controlled examples only.
