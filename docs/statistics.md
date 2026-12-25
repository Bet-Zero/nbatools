# Basketball statistics and evidence

## Capabilities and data coverage

The same ordered selection supports logs, counts, comparisons, splits, records,
sums, averages, highs and lows, rankings, streaks, rolling stretches, postseason
history and filtered rates. Inspect the returned sample and exclusions before
drawing a conclusion. The [data guide](data.md) distinguishes the held backup
from the separately built local candidate.

| Evidence in the candidate | Supported scope and limits |
| --- | --- |
| Historical games | Regular seasons and playoffs from 1996–97 through 2025–26. Exclude play-ins. Career and all-time mean the covered years only. |
| Current regular season | 2026–27 through December 14, 2026. All 380 finals have paired teams, player scores, standings, possessions and starter roles. The 498 participants include 64 rookies and all have verified service years. |
| Positions and service | Season rosters include traded players. Use the historical NBA directory for first-season evidence and missing positions only in the last listed season. Some historical player-seasons lack position (697), exact service (1,555) or rookie evidence (93). |
| Participation and playing time | The 60 completed competitions still contain 3,586 unresolved appearances. Uncertainty can affect counts, averages, eligibility and ordering. The current slice has verified participation. |
| Game ratings and pace | Regular season 2024–25, both 2025–26 competitions and current regular season. Other seasons require the complete team sample and a matching published season statistic. |
| Periods and roles | [2,545 verified games](data.md#records-within-a-game) in the 2024–25 regular season and both 2025–26 competitions. The 2024–25 playoffs and current season have separate starter evidence. |
| National broadcasts and reported rest | The qualified schedule lists 306 regular-season and 85 playoff games in 2025–26 and 80 of the first 380 finals in 2026–27. Reported rest needs case-specific official reasons. Unreported absences cannot supply a reason. |
| Shots, clutch, on/off and lineups | Three games have ordered actions, including credited assists and three-point areas. Two have matched rotations. Lineups are season totals only. See [court evidence](data.md#records-within-a-game). |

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
  2024 means 2023–24. The 2019–20 season includes the August 2020 restart
  and the Finals through October 11, 2020. Within that season, October in
  the regular season means 2019 and October in the playoffs means 2020.
  Titles by calendar year use the year the Finals ended. Exclude play-ins.
  Count playoff appearances by distinct season, series wins by completed
  series and titles by completed Finals wins.
  Respect historical series lengths. Team titles alone cannot establish player rings.
- Apply comparisons to unrounded values. “Over 30” excludes 30, “30+” includes it.
  Preserve parentheses and the owner of each condition. A row satisfying both sides
  of an OR counts once. A missing value cannot qualify as zero.
- Order by date and game ID. Establish the requested context before taking a window.
  Check “in his last ten” within those appearances. For “last ten qualifying games”
  filter first. A team's last ten can include games a named player missed.
- A failed test in a verified appearance breaks a streak. A verified absence
  skips an appearance but interrupts a team-game run requiring that player.
  A disputed zero can fail a scoring test without proving an interruption.
  Mark affected runs and rolling windows incomplete, including a possible
  current run. An unresolved slot in a last-N window can displace an older game. A disputed zero at either edge can also supply
  an entire rolling window. Count maximal consecutive runs.
  A current run reaches the latest eligible game. For equally long runs prefer
  the more recent one. A rolling stretch uses adjacent games.
  Compare team stretches within one season. Ranked non-overlapping stretches
  discard lower-ranked windows sharing games with a higher-ranked selection.
  Pregame features can only use earlier games. Rest counts intervening days.

## Participation decisions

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
on the correct side of the matchup. A named player's thresholds, role, position
and rookie status must all match that appearance. Whole-game presence cannot establish shared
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
| Clutch | Trusted fourth-quarter or overtime events with at most five minutes left and a pre-action score gap of at most five points |

Actions are FGA + 0.44 × FTA + TOV. Minute share is player minutes / (team
minutes / 5). Match team and opponent totals to the player's selected games.
Use five times the verified elapsed game clock for team minutes in player rates,
team-minute measures and filters on either side. Without a verified game clock
we expose the reported team box total and label its basis. It can include rounding
from the individual player logs. A period has its own box and clock.
The current player log retains deciseconds. Before using them for a minute boundary,
verify that both sides sum to five times the independently observed duration. Keep
a separate scorer clock when available. A zero entry still needs participation evidence.

For older games use the reported precision unless a verified clock supersedes
it. Never promote a rounded zero to exact playing time. A verified rotation
can contain an actual zero-tick substitution. A disputed appearance stays out
of both “with” and “without” on an uncertain side. The historical clock
supplement recovers 800 player times across 38 games. Two other games still
have 43 unresolved times and two disputed appearances.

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

The official 2026–27 TeamGameLogs total includes team-only turnovers. The
December 10 candidate reconciles 10,729 turnovers including 559 team-only.
Through December 14 the corresponding counts are 11,497 and 598.
Each refresh checks team totals and the individual credits separately.
Ty Jerome has three turnovers in `0022600302` and Walter Clayton Jr. has
two in `0022600330`. Historical team boxes count turnovers assigned to players.
A mixed historical and current
sample consistently uses player credits. On the held generation, team turnovers
and any rate that needs them are unavailable for the current slice.

## Situations and sources

- Regular-season standings use the selected season's latest qualified snapshot.
  The response gives its date. Winning teams are strictly above .500 and
  losing teams strictly below it. “.500 teams” have even records. “.500 or better”
  and “.500 or worse” include those teams. Records entering a game use only
  earlier games in that competition.
  A first game has no prior percentage. A descriptive mean of standing or
  pregame percentages weights each selected team game once. The win percentage
  of the matching games themselves is wins divided by decisions. Rest requires
  an earlier game for the relevant side and a rest advantage requires both.
  Exclude and disclose missing dates or service years when measuring them.
- Identify playoff teams by postseason participation. Build rounds and historical
  series lengths from the whole postseason before filtering. Apply date limits
  to series completion. Starter roles use the trusted file containing 12,300
  starts in the 2025–26 regular season. The player log's zero flags cannot
  identify reserves.
- Current rosters retain appearances and verified service for players who
  have since left a team. Reconcile new participants with the NBA directory,
  bios and team rosters. A new appearance alone cannot establish rookie
  status. Check five starters per side against the official starting positions,
  including when a box changes but the scores do not. Conflicting evidence
  holds the update. Recalculate standings and ratings through the same final
  game as the team and player logs.
- Quarters, halves and combined overtime use time or credited activity in
  that period. Report the period margin separately from the final margin.
  Wins and losses always use final scores. A correction to the full-game box
  may differ from period credits.
- For 2025–26 regular-season event measures, select explicit game IDs
  `0022500003`, `0022500622` or `0022500726`. Count clutch credits from the
  qualifying events. The second game has no such events. Matched on/off
  intervals are available in the first two games. The double-overtime game's
  stint differentials disagree with the player boxes, so withhold on/off there.
  For shared minutes, match both teammates in **every** requested game.
  Intersect their verified elapsed intervals before converting deciseconds to
  minutes. “On the floor without” counts only the first player's time outside
  the second player's shifts. Include a matched game with zero qualifying
  time. Whole-shift points and differentials cannot be assigned to the overlap.
  Season lineup comparisons use actual five-player units, unit minutes and
  published rates. A unit's game log cannot be derived from its season totals.

### Calendar, building and score filters

See the [game reference](data.md#search-game-reference) for the exact seasons
and source checks. These fields use the existing game conditions and grouping
keys in both request versions.

- `all_star` selects `before` or `after` in the regular season. An undated
  break uses the latest completed event. “Since the break” starts on the first
  resumed game date and can cross seasons. A season restriction keeps just
  its post-break games. In a career comparison, omit the cancelled break
  and disclose the last completed season. Compare the same subjects on
  both sides, applying minimums on each side. A cutoff on both sides
  matches qualifiers by subject and season. Separate leaderboards rank
  each split independently. Scoring changes use PPG.
  Shooting percentages pool attempts and changes use percentage points.
- `arena` selects the physical building under its [canonical name](../src/nbatools/data/arenas.py).
  Aliases include former names of the same building. Without a date, a named
  arena uses available history. `venue` still means home, away or neutral.
  A visiting player needs an away designation. A team or city alone does
  not identify a building. Named international sites and the three 2020
  bubble courts use sets of buildings. Designated neutral locations are
  available from 2024–25. Earlier schedules can designate a nominal home
  team at a neutral site. Missing sites can make results provisional.
- `weekday` uses the full day name on the official game date. `day_type`
  selects `weekday` or `weekend` (Saturday and Sunday). Recurring dates
  use `calendar_day` (MM-DD) and `calendar_month` (full month name).
  They pool the requested day or month across years. `cup_stage` accepts
  `group`, `quarterfinal`, `semifinal`, `cup` for all three, or `non_cup`.
- `previous_result` (W, L), `previous_venue` and signed `previous_margin`
  use the immediately preceding team game in that season and competition,
  including games the player missed. Calculate them for either side before
  filtering. Openers have the label `opener` and no previous margin.
- Use `max_lead` or `max_deficit` for either team's game high including
  overtime. Use `q1_lead`, `halftime_lead`, `q3_lead` or the matching
  `_deficit` fields at quarter ends. Opposite margins are zero. A tie has
  two zeros. For “down 10” use at least ten during the game and exactly
  ten at a stated checkpoint. “10+” always includes larger margins.
  Signed `q1_margin`, `halftime_margin` and `q3_margin` include deficits
  as negative values and support averages, totals and extremes.
  A comeback requires a final win and a blown lead requires a loss.
  In a streak, each game must meet both score and outcome conditions.
  A winning record in qualifying games uses just those games. A filter
  on opponents with winning records uses their regular-season standings.
  Player results use the team score in games the player appeared in.
  They cannot establish who was on court. A study can use a score field
  in a `count_if` test or as the `rank.column` when grouped by subject
  and game with one source row per group. Test each side separately
  before counting distinct games. A share of games featuring a comeback
  uses all eligible games and either team's result. A win rate after
  trailing uses only the team games that reached the requested deficit.
- Missing competitions stop a score query. Only an explicit
  `score_coverage: "verified_seasons"` multi-season team request may
  omit unavailable competitions. Show the omitted seasons and
  `complete: false` with the result. Neither summary highs nor quarter
  margins establish the order of two leads or a score at a specific clock.

## Search defaults

English uses one America/Detroit request date. Without a season, use the
current regular season. An unspecified playoff year uses the latest playoff
season. Career and historical season comparisons disclose their starting year.
Keep explicit dates and ordered windows fixed. Never expand a zero-match search
or pretend an overdue game has happened.

Ordinary named player measurements default to per-game figures. “Most points”
and “most points per game” use different calculations. A team's record uses
wins and losses. Unless specified, the minimum is one appearance or team game
with no attempt floor. Apply explicit game minimums per subject before ordinary
splits and per subject-season on season boards. A rolling attempt minimum belongs
to each window. Ranks use full precision, share a tie position and skip the
corresponding following positions. A requested top or bottom rank includes
cutoff ties. Older game definitions with a plain limit retain their display
cap. A page size never changes the population.

For a leaderboard at each building or on each side of a break, qualify and
rank within each split. “Each season” produces independent annual rankings.
“In a single season” compares qualifying seasons together. A count of
distinct players across seasons includes each player once, even if they
reach a milestone in several seasons.

“Lakers record in Denver” selects Lakers road games against Denver. “Last
night” uses yesterday’s Detroit calendar date. A career or season high needs
a statistic and ranks single games including ties. A combined score counts
both teams’ points once per game. Points allowed and a named team's bench or
starter production default to per-game averages. Ask for a total to sum the
games. For role production, sum qualifying appearances within each team game
before averaging. A team’s first or last games use the team schedule even when
the participating players change.

“When did the Bulls play the Knicks?” uses the meeting log. “Most points in a loss”
ranks individual games, including ties. “Most points in losses” adds the
points across losses. Bench scoring leaders are players unless the question
asks for teams. Lower defensive ratings rank better. “Highest” still means
the largest numerical rating.

Averaging a double-double requires at least 10 per game in two of points,
rebounds, assists, steals and blocks over the selected sample. A triple-double
requires three. Counting achievements counts each qualifying player appearance.
Asking how many players averaged a statistic tests each player's average before
counting distinct players. Career team counts use distinct franchise IDs from
covered appearances, including repeat stints once.

League and club scoring and assist leaders default to per-game averages.
A club leaderboard ranks players using only their appearances for that club,
including any opponent and participation filters. Explicit totals and “most”
use cumulative production. Shooting percentages pool makes and attempts per
player before applying the attempt minimum. A singular leader includes ties.
No official award eligibility minimum is assumed. For a named
league rank, qualify and rank every peer before showing the requested row
(`rank.focus_id` on a final study source). A ranked month with a minimum
must meet it in that month. PRA adds points, rebounds and assists on one
basis, either per appearance, as totals or in one game.

A season shooting cutoff tests pooled makes divided by pooled attempts. A game cutoff
tests each box. Bare positive box thresholds and paired box differences
are minimums. Use “exactly” for equality and “over” for a strict threshold.
“How often do teams win” pools qualifying team games. “Records by team”
keeps one denominator per team. A missed-game rate uses appearances plus
verified rostered absences on the specified side. A verified empty count
can contribute zero (`count_empty` on a scalar count summary). Missing
evidence still carries uncertainty. A comparison with an absent opponent
needs a baseline of all meetings or games that opponent played.

## Paired finals and groups

Match reciprocal team records by game ID. Count each final once. In “how
often does the team making more threes win?”, orient by made threes and use
only unequal, verified pairs as the denominator. Asking for the fraction of
**all finals** includes ties in the denominator. Report missing evidence
separately. Test a second condition and compute differential bands from the
original team's perspective, even when it lost the game. Each difference
can have its own minimum or exact margin. Taking more shots compares
attempts. Making more compares baskets.

For a fixed group, exclude outsiders. Each meeting contributes one win and
one loss across reciprocal cells. The diagonal is inapplicable and an unplayed
pair has no decided games. For a ranked group, compare exact win fractions
across the regular season and include cutoff ties. A dated ranking uses games
through that date. Final-season membership requires a completed season.
Entering ranks use only earlier dates. Teams at 0–0 are unranked.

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

## Stat lines (analysis v1)

Use the [catalog](../src/nbatools/statistics/stat_lines.py) for full-game player
appearances or team sides. First apply the ordered game conditions, including
any last-N step. Each minimum tests **that same sample** independently. A
minimum by player and team tests each pairing separately. A minimum by player
and season before grouping by player, season and venue can admit both venues
even if neither has enough games alone. Minimums may also use keys absent
from the output. For example, require four meetings per opponent and 280
free throw attempts per month, then summarize by team and venue. A game
must meet both rules, each tested before the other removes any games.
Without explicit floors a row needs
one game and no shot attempts. The ordinary single-measure defaults above
have not changed.

Compute each displayed total, average and shooting fraction on the games
left in its group. Wins and losses describe the team’s final result in those
same games. Win percentage divides wins by wins plus losses. A player line
uses that player’s appearances. A team line counts a game once even when
several teammates pass the same test. Team plus/minus uses the margin from
the two final scores. An optional absent input leaves only its column missing.
The response gives each rate's underlying numerator and denominator in
`rate_inputs`. In a calculated cutoff use 0.45 for 45%. Cutoffs combine with
AND. Neither `ne` nor any other comparison matches a zero-attempt rate.
Unknown inputs can make eligibility uncertain. Rank only after these tests.
`within` starts a new competition for each distinct peer key. `top` includes
every tie at the cutoff. `limit` only caps display. Qualified counts include
all qualifying groups before the top selection.

### Ranking with unresolved appearances

The displayed sample contains verified games. An unresolved zero can change
an average, release an entire sample at a minimum or add a new group. A game
with no shot attempts leaves a shooting percentage alone, provided it cannot
change the eligible sample in another way. Use the game date for the calendar
month and the starting season year for the decade on both kinds of records.

For each group, test the possible samples against the same minimums, formulas
and calculated cutoffs. Keep changes linked when one minimum can admit games
in several groups. Compare unrounded scores within each competition. Count
strictly better scores for position and equal scores for ties. Include everyone
at the requested rank, in either direction. A possible tie can preserve first
place while leaving the number of leaders and membership uncertain.

Certify each claim separately. A known score can have an uncertain position.
A changing score can have a fixed position. A player who could move between
third and fourth still belongs in a top five. A change outside the requested
ranks need not affect the answer. A proven answer can have incomplete sample
counts, which are marked separately. A missing optional input remains
unavailable with its own warning.

When evidence could change a ranking, keep the requested order, peer groups
and cutoff on verified games. Label provisional positions, retain confirmed
ones and identify possible additions where the keys are known. A legacy
display cap keeps its original full-board counts and certainty fields.
Assess the entire displayed prefix before paging, including cutoff ties.
If only the wider list is unsettled, explain that separately. English
leaderboards with an explicit aggregate and a minimum use analytical ranks
when representable. A last-N window always precedes sample qualification.

For named samples, changing statistics have no exact value. Read their
bounds separately from qualification, position, ties and membership.
Individual bounds need not occur together. Open a group for jointly possible
values when available. The records illustrate one consistent history with
disputed appearances excluded. A milestone uses its own crossing game in
each history. Before and after exclude that game. Through and from include
it. A history that never reaches the milestone supplies no dependent sample.

In a last-N sample a disputed game and its replacement compete for a slot.
A subsequent filter can remove the game that took the slot. Keep those
steps in order. When filters or nested windows hide a candidate, bounds
can be conservative about which replacement is required. Unknown grouping
keys, future games or work beyond the [proof limits](architecture.md#versioned-game-analysis)
can also prevent a conclusive answer.

## Period samples

Select one quarter, one half or combined overtime on a named games step.
Compare all four quarters or both halves by keeping the period in the group
and in each minimum. These are overlapping views of games. Never add halves
to quarters. Regulation excludes overtime. A double overtime supplies one
combined OT box per participant. Only games with time or credited activity
in the selected period enter that player's sample. A blank box with no
time and no credits supplies no appearance. A credited rebound at a displayed
zero establishes participation but cannot establish a minutes rate.

Points, margin, opponent and team box filters use the period. A period can
be won, lost or tied. Final wins and losses, final margin, the original
starting five, venue, competition and rest describe the game. Full-game
points in a period sample use those same participating games. A player
can play different numbers of first and fourth quarters. To insist on both
in the same game, match player and game IDs before accumulating. A period
meeting cannot prove simultaneous minutes. Use one period per appearance
clock. Establish career starts, team changes and roster presence on full
games before matching the selected records.

A validated partition needs all six regulation views, matched clocks and
sides, agreement between quarters and halves, tied regulation before OT
and scoring that reproduces final boxes. A later correction to a rebound,
attempt or other individual credit need not identify the changed period.
Both search interfaces withhold that input for the affected subject and game.
Other measures remain usable. Where possible, the final box bounds the
missing count. A made shot needs an attempt, including each make outside
the selected period. For example, with eight final attempts and four
known makes elsewhere, at most four attempts belong to this period.
The scores of the two sides bound a missing player plus/minus.

An attempt minimum passes when even the lowest possible total qualifies,
fails when the maximum falls short and otherwise leaves eligibility open.
An unresolved denominator can leave a rate missing with a range while
the entire top five is certain. If zero attempts remain possible, a rate
can be undefined. Never use an endpoint as the observed statistic.
When the order is unsettled, the display can use the lower endpoints
to order a provisional list. Rank and tie checks consider both extremes.
Single-stat searches and named samples use the same checked inputs, minimums
and calculations for equivalent period questions. A filter for a single
player or team keeps that evidence even when the display groups only by
venue or outcome. If a pooled rate or game extreme lacks an input and
has no equivalent calculation, split by subject and inspect the ranges.

Known makes and known
missed threes each require an attempt. A rebound total includes every
verified offensive and defensive rebound. If all player credits add to
the final team total and reconcile to the original periods, their bounds
also constrain the team. For Houston in Q2 of `0022500792`, the other
players took 17 shots. Jabari Smith Jr. took four or five, giving the
team 21–22. Supporting records keep disputed credits blank and show
their lower and upper bounds separately.

A credited 0:00 counts as an appearance. Missing clocks can be encoded as
zero, so no precise elapsed time follows. Bound it by the available time
for five players, allowing a second of rounding per positive teammate
clock and at most the period length. A minutes denominator that could be
zero cannot establish a rate.

## Credited actions and field goals

Named shot and clutch samples require explicit verified games. The subject's
denominator counts games with a qualifying action. A blowout with zero clutch
actions counts as checked, with no qualifying row. A game lacking an ordered
timeline makes the request unavailable. Game outcome always uses the final
score. An action is **clutch** when at most 5:00 remains in Q4 or any
overtime and the margin immediately **before** it is at most five points
in either direction. Both limits are inclusive. A three taken up five
qualifies whether it goes in or misses. A three taken down seven does
not qualify even if it cuts the deficit to four.

Order the complete game by the source sequence before selecting shots,
free throws, players or teams. Each free throw uses the state left by the
previous event, even at the same clock. A new game starts a new timeline.
A missing score, ambiguous sequence or unexplained score correction prevents
a verified answer. Supporting actions show both scores and the source order.

Shot points exclude free throws. Reconcile shots and turnovers by player and
team, ordered scoring changes and both final scores before selecting attempts.
Match original NBA actions by game, action and sequence numbers, side, person,
clock, period and score. Three-point areas also need consistent court coordinates
and distance. No two-point location claim is available. An optional period
on the shot selection uses event time independently of period boxes.

A credited assist identifies the passer on a specific make. Check the team,
the shooter's identity, the other player's identity and both team and player
assist totals. A passer split or named-passer filter counts only credited makes.
Never compute a shooting percentage for that link. Misses do not identify a
passer. To measure the share of baskets assisted, divide assisted field goals
by all makes in the same unrestricted shot sample. An action or season unit
cannot establish shared minutes, a defender, a possession or a second chance.

## Comparisons and time windows

**Calculations.** Use totals from the same selected games for scoring share
(player points divided by team points), per-minute rates and FTA/FGA.
FTA/FGA can exceed one. A percentage entered without a percent sign in a
calculated filter is a fraction. Changing .45 to .50 gives 5 percentage
points or a relative increase of .05/.45. A zero denominator is undefined
and fails both a comparison and its inverse. Count conditions after computing
group measures. A triple-double average means three or more averages at
least ten among points, rebounds, assists, steals and blocks.

Numeric bands include the lower edge and exclude the upper edge. Combine
them with splits such as outcome and venue. Rest advantage is own rest
minus opponent rest. Missing inputs, undefined rates and empty grid cells
are distinct. Subtotals combine eligible records and recompute rates from
their inputs. Later steps use detail groups only. Medians use the middle
value or the mean of the two middle values. Consistency uses population
standard deviation across individual games, with smaller values more consistent.

**Matching.** Calculate independent samples first, then pair qualified keys.
Use player or team ID and retain season when matching year for year.
Head-to-head samples first require opposing appearances in the same game.
Apply each game condition to the subject independently. A win requires only
the subject’s team to win. A meeting does not prove shared minutes. A benchmark can use fewer keys. A league
average weighted by games gives each qualifying appearance equal weight.
Weighting by player instead gives each qualifying player equal weight.
Specify equal weights or a volume when averaging a shooting fraction. Use
the attempt count to pool ordinary shooting percentages. Percentiles use
the weight of strictly worse peers plus half the tied weight, divided by
the whole peer weight before a rank cutoff. Zero total weight is undefined.

**Order.** Game conditions precede the named window. Its additional filters
and age limits follow numbering. Minimums then apply to the remaining games
in each window. Sort by date with game ID breaking same-day ties. An appearance
clock advances on selected appearances. A team clock includes all scheduled
finals in scope, even when the player did not appear. It makes no roster claim.
Calendar days are inclusive. Explicit sample dates anchor calendar bounds,
otherwise the first and last selected games do. A gap is elapsed days from
the preceding selected game. A break occurs only above the chosen limit.
The first game has no prior interval. Running and full rolling windows end
on selected game dates. Overlapping windows can share appearances.
A best stretch includes all tied endpoints.

Require verified regular-season career starts to count from debut. Age uses
completed years on each game date for age groups and elapsed days for
oldest or youngest single-game rankings. A single season without a roster
can use birth dates from the preceding roster. Missing or conflicting dates
cannot establish an age test. Unverified candidates can leave a rank open.
A change of team links adjacent observed spells by the first game on the
new side. A return produces its own change.
Compare available appearances on each side, including short windows with
their observed sizes. This measures a change in performance and cannot
identify a trade or its cause.

**Earlier results.** Season ratings use the NBA's reported precision at the
last final, reconciled to complete team game records. A named player’s season
rating uses the published on-court rate only when the final date, competition
and appearance count agree with the verified full season. A current abbreviation
in a snapshot must resolve to the same franchise ID as the season's games.
Use the historical game labels for that period. Defensive rating is
points allowed per 100 possessions, lowest first. In 2021–22 Cleveland and
Memphis tied for fifth at 108.9. Jaylen Brown scored 196 in eight games
against the six qualifying teams. Removing Memphis yields 178 in seven and
would incorrectly meet a 25-point floor. A missing score can change the
opponent set. Carry that uncertainty through game selection and distinct
season counts. Apply all required averages to the same player-season before
counting it. Earlier dates can also supply inclusive or strict game cutoffs.
Test dates against the full possible range of the boundary. An unresolved
appearance between two known games cannot change either endpoint.
