# NBA Tools

Ask an NBA statistics question in ordinary English or basketball shorthand.
Guided search can also build or edit a definition. The answer shows who qualified, which games counted,
how the statistic was measured and where the evidence ends.

Check the [production website](https://nbatools.vercel.app) and its
[current cutoff](https://nbatools.vercel.app/freshness). The
[release checkpoint](development.md#release-decision) distinguishes the live
version from work under review. [Period and action samples](data.md#records-within-a-game)
have narrower coverage than game totals.

## Search review standard

Read the answer with the question hidden. A fan should understand who did
what, when, over how many games and under which conditions. Choose the answer
from the resolved request and verified evidence before applying a style.
Classic includes a short basketball sentence. Keep the player, team mark,
accent and compact controls stable across small edits. Use a neutral fallback
for mixed teams. Distinguish the seasons searched from a player's career.
Keep material uncertainty and delays close to the finding. Put routine
definitions in **What counted?** and leave charts closed.

Read the Classic sentence aloud. Connect short stat lines in one thought.
Pair each ordinary shooting percentage with its own makes and attempts.
Open **What counted?** to see weighted formulas. Check the actual game dates on
career answers. Limit delay warnings to the seasons the question can reach.
In a calendar, name missing months only when the evidence establishes the
gap. Show a possible rank separately from a verified value, and vice versa.

Try the same player's last ten games as a list, an average, a count and a
filtered line. The list should summarize the actual games, the average lead
with the stat and the count name the unit. On a single-player answer with
game evidence, expect five recent qualifying games or all if fewer. Check
the total, reach the full line and every game, sort the full sample and
return from a box score to the same row with keyboard focus. Splits keep
both logs one tap away. Rankings, comparisons, periods and linked studies
retain their own evidence. Explain gaps. Never summarize from a visible page.

Change the requested stat on a game log and a quarter log. The named stat
should lead both. For a breakdown by game, check the dates, opponent when
available and original game ID after sorting, opening a row and exporting.
Keep period credits distinct from final scores and zero makes distinct
from zero attempts.

Use one decimal for ordinary averages and shooting percentages across the
card, table, charts and sharing. Keep counts whole, preserve small nonzero
differences and special units, and use source precision for calculations,
rankings, inspection and structured files.

Compare actual phone and desktop screenshots with the approved designs,
including 320 and 375 px, enlarged text, light and dark themes and all four
styles. Check an unfamiliar subject, a changed filter, saved and shared
answers and downloaded graphics. Verify the same game IDs, evidence order
and artwork permissions. Style changes should reuse the answer. Have an
independent reviewer read cards before seeing the queries, then check them
against the requests and records. Repair and rerun any material failure.

## Try Search locally

Type a name and a stat such as “Maxey PPG”. Picking a player or team inserts
the name. Pick a suggested question to run it, or use its arrow to fill in the
text for editing. Use the up and down arrows to select, Enter to run and
Escape to dismiss suggestions. You can always type the entire question.

1. Enter “Maxey PPG w/o Embiid in 2025–26” and press Enter. Select **Follow up**
   and ask “Wins only”. On the reviewed records Maxey scored 479 points in 16
   wins without Embiid (29.9 PPG) and 671 in 22 wins with him (30.5 PPG).
   Open either row for its five most recent games. Sort by points, choose
   **Show all**, open a box score and return to the selected game.
   Long logs open with the latest games. **Next games** retrieves older
   pages as needed. Sorting, filtering, charting a trend or exporting the
   whole log waits for the full sample, reusing pages already loaded.
   Use the pencil to switch to APG or change the conditions. **Show chart**
   opens comparisons, trends and distributions. **What counted?** explains
   the sample. When a current season has overdue games, the note covers the
   league. It does not establish which players missed games.
   From “Maxey total points without Embiid in wins in 2025–26”, **APG** or
   **assists per game** changes the answer to 101 assists in 16 games (6.3
   APG). **Add APG** keeps the 479 total points alongside that average.
   **Add assists** instead inherits the total. Use **Replace points with APG**
   to change one column, or **per game** to change just the calculation.
   Explicit units apply to their own columns, including when the same stat
   appears as both a total and an average. For example, “three-point field
   goal percentage” uses 49 makes on 137 attempts in those 16 wins.
   Changing a 3P% leaderboard with a 50-attempt minimum to APG keeps the
   50 three-point attempts as a separate qualification.
   A one-sided answer features the requested sample. A verified second
   sample stays in the table as **Comparison**. Ask for “with and without”
   to give both equal space. When Search resolves a signed difference,
   the card shows the first displayed side minus the second.
   A tie is distinct from a difference smaller than the display precision.
   Select a split to see its games under the selected row. Matching game
   stats line up with the summary when space allows. Select a game for
   its box score. **Back to games** returns to the selected game in the
   sorted log. **Hide games** closes that sample.
   **More options** changes the card style without changing that meaning.
   Classic is the default. Context adds sample detail, Comparison aligns
   comparable values, and Minimal shortens dense lines. The table keeps the
   full line. Changing styles leaves open logs intact and carries over to **Share**.
   Under **Table columns**, choose **Mine** and pick extra stats in order.
   **Reorder** moves them. GP and the requested measures stay first.
2. Try “Who averaged the most points in wins with at least five assists in
   2025–26, minimum 10 such games?” Luka Dončić leads 91 qualifiers with
   1,344 points in 38 games (35.4 PPG). Open his name and choose **Full view**
   to inspect his log or compare players. Select **GP** to go directly to
   his games. **Find** narrows the table while
   preserving the ranks. Return to results to resume browsing.
   **Preferences** lets you switch between team marks and small headshots.
   Photos and marks come from the [approved collection](../frontend/src/assets/README.md)
   when enabled. An image approved only for display stays out of exported
   graphics. When a portrait is unavailable, the card shows a jersey with initials.
   A neutral jersey avoids assigning a team when the sample spans clubs.
   Try “Maxey vs Tatum PPG in 2025–26” for separate appearances or specify
   “head to head” for opposing appearances. Each side has its own sample.
   **What counted?** shows the totals behind the averages. Sorting the table
   keeps the original comparison and its direction. Three or more names use
   compact rows in the requested order.
   For “How often does the team that makes more threes win?”, the win rate
   excludes games tied on made threes. Add **including ties** to use all
   games instead. Ties then count as misses for the winner's test.
3. Use **Quick edit**. Raising five to six leaves 59 players. Exactly
   five leaves nine. Restore the five-assist floor and rank by assists to see Nikola
   Jokić lead at 11.4 APG. For shooting percentages, you can combine floors
   such as “minimum 6 such games and 17 attempts.” The builder also accepts direct IDs.
4. Bookmark the question on this browser. In **Saved**, tap a question to
   run it again. Use the row menu and **Load** to change filters, then search
   and select **Update saved**. **Edit** opens
   the label, tags and other saved details. Pin favorites, export a backup before
   clearing local data and import validated files to move between browsers.
   A saved English “this season” follows the calendar on rerun.
5. In **Share**, select **Card**, **Table** or **Both**. When more rows
   are available, Share opens on **Card**. Choose **Table** or **Both** to
   load the remaining rows. For a large export, wait for **Resume** if
   Search pauses at the request limit. It keeps the rows already checked.
   Tap the preview to inspect the image. **More export options** includes a
   link for someone with access to the same data version, files in JSON,
   text or CSV, and row and column choices. Check the row count. Full tables
   include all eligible rows across pages. Choose a range or game log for a subset.
   On a one-sided split, uncheck the comparison row in **Table** or **Both**
   to export just the requested sample. **Card** keeps the original emphasis.
   Column choices apply to images and the clipboard. Data files retain all
   fields for those rows. The overflow menu also offers current-page exports.

If the search finishes but the result display cannot load, choose **Retry**.
Search keeps that result in memory for a display retry without another query.
Starting another search or reloading the page clears this retry. If the site
has updated in the meantime, reload and search again.

**Guided search** starts with a player, team or ranking. Open a line to
change it and check the sentence as you go. “Last 5 wins” and “Wins in last
5 games” select different samples. **Edit all fields** opens the full editor.
**Edit as text** preserves the exact definition, including condition order.

A new question starts fresh. Use **Follow up** to change the previous one
and **More options → Search steps** to revisit recent branches of that
question. With contextual interpretation, try “Against Boston” or “By month”.
For a question like “How many players averaged 20+ points in 2025-26?”,
**By month** checks the average within each month. A player can qualify
more than once. The card names the peak month or tied months when the
counts are complete. If a change is ambiguous, keep the previous answer
and clarify the edit.
Inspecting a calculation step, page or game leaves Recent unchanged.
**Preferences** controls appearance, default card, table density, page size,
history and what the home screen shows. Choose **Examples**, **Recent** or
**Nothing**. Back up saved questions before clearing browser storage. A
storage warning means changes may last only for this session.

Try “How often did the team with more threes win in 2025–26?” or “LAL BOS DEN
NYK OKC DET PHI PHX MIL TOR records against each other in 2025–26”. Inspect
the games behind a record, then use **Quick edit** to change the question.
For “Teams record when they have 10 more rebounds 2025-26”, compare each
team’s games, record and win percentage with the combined win rate.
**Show records** switches between the team breakdown and the combined sample.

### Follow a player through a season

- For a rate such as “Jalen Brunson points per 36 minutes 2025-26”, the card and
  shared graphic feature the requested rate. The table keeps the inputs.
  First and last games follow the order of the filters. A win filter before
  the first ten games selects ten wins. Applied afterward, it keeps only
  wins among those ten games.
- A breakdown by opponent shows examples in the returned order. Ask for a
  ranking to identify a leader. First place can be certain even when a
  player's total still has a range or other players might qualify.
  With one selected player or team, the answer says whose best it was. A
  leader’s sentence names every condition on the search.
- “Highest scoring games” ranks each player performance separately, so a
  player can appear several times. Ask for combined scores to see both clubs
  in each game. An unsettled ranking can still show a verified average with
  its possible positions.
- Ask “Jokic net rating 2025-26”. The rating is his team’s point differential
  per 100 possessions with him on the floor. **Quick edit** can switch to
  offensive or defensive rating. The season must be complete.
- Ask “How often does Luka miss games 2025-26”. The denominator includes
  appearances and verified rostered absences. A season or venue change
  applies to both counts. A verified zero counts, while unresolved dates
  can prevent a confirmed rate. When the evidence supports a range, the
  answer and exports show it with the partial coverage warning. **Research
  steps** opens the two samples.
- Ask “Where did Luka rank in total assists in 2025-26 min 35 games?”
  Search ranks all qualifying players before showing his position. Change
  the minimum to see whether he still qualifies, or try “By venue” to see
  his position in each comparison.

With an explicit season, **Saved** and **Recent** keep the resolved definitions
for these examples. **Copy definition** preserves the calculation and filters.
CSV and text files include the request even when evidence is partial.
On a record, `value_basis` describes the win fraction and `sample_metric`
identifies the statistic behind the separate total and average.

## Try stat lines locally

Ask “Which players averaged at least 25 points, 7 rebounds and 7 assists over
50 or more regular-season games in 2024–25? Include shooting percentages and
turnovers.” Open a name for the games. Choose **Quick edit** to change a
cutoff, add a road-game filter or rank by assists. Starting from scratch,
choose **Guided search → Advanced research → Game builder** and then
**Build a stat line**.

For a separate leaderboard on each team try “Top 3 players per team by
average points in 2024–25, minimum 20 games per team. Include assists and
turnovers.” Try “Rank teams by average assists and total steals in road
losses in the 2024 playoffs, minimum 2 games. Include FT% and turnovers.”
Use the builder for other combinations. **Filter games** tests individual
games. **Filter calculated columns** tests the result for a whole group.
To compare records, try “Rank teams by win percentage and average rebounds
in 2024–25 road games, minimum 20 games. Include wins and losses.”

Try “Top 5 by true shooting in 2023–24, minimum 500 FGA” or “Top 10 FG%
in 2002–03, minimum 20 games.” These requests include ties at the cutoff.
A minimum number of games does not require a minimum number of shots.
The card and shared graphic distinguish a season total from a per-game
condition. For example, “minimum 1,000 minutes” checks accumulated minutes
across the selected games. A player can clear that cutoff even if the
exact total is unavailable. Bench and starter averages use appearances in
that role. Check the sample size before comparing players. Search applies
no automatic minimum number of appearances.

Shooting leaders and their shared graphics show attempts and flag rankings
with no attempt minimum. True shooting separates FGA and FTA when available.
Its weighted denominator is not a count of attempts.
In 2002–03 the first nine places are secure. Tenth shows the position on
verified games and a possible range. Change the season to 2008–09. All ten
positions are secure even though one percentage can change. The table,
supporting games and exports distinguish confirmed and provisional results.
A **Verified** game count can increase as appearances are resolved.

Structured saves retain their resolved seasons. An English question with
relative dates resolves them again on rerun. Both use the latest available
data. Export JSON to preserve the actual answer.

## Compare and calculate locally

In **Guided search → Advanced research**, choose **Compare & calculate**
and load a starting example. Each step is
editable. Open a sample to set its own competition, dates, game conditions,
measures and minimums. Use **Add step** to calculate on the result, compare
samples, summarize groups or use an earlier set or date to select games.
Changing the page size leaves every step's input intact.

For a linked result, try “Who averaged at least 25 PPG and 7 APG against
top-five defenses in at least three seasons from 2018–19 through 2023–24,
minimum ten games per season?” The answer groups players by the number of
seasons that met both thresholds. **Research steps** opens the team ratings
and qualifying player seasons. **What counted?** shows the definitions,
exclusions and data version. Open a name to inspect the records behind it.
An uncertain milestone can have different last games and averages. Read
each date with its corresponding average. When the records establish a
short list of alternatives, the table lists them with “or”. A range alone
does not establish which combinations of dates and values are possible.

Use **Record type** to select a game, a period, shots or clutch actions.
For all quarters or both halves, group and qualify separately by period.
Load **Q3 starts before and after the first team change** to see a date
from one step filter two later samples. The date is the first appearance
for the new team in the selected games. An official transaction date would
require separate evidence.

Try these questions in English, then **Quick edit** to change one rule.

- “Top 5 increases in points per game from regular season to playoffs in
  2023-24 minimum 50 regular season games and 10 playoff games without a
  drop in FG%.” Change the second minimum or remove the shooting test.
- “Who averaged a triple-double in 2024-25 minimum 30 games?” Inspect the
  five category tests. Or try “Top 5 players by share of team points in
  wins in 2023-24 minimum 20 games.”
- “Each player's best 5-game scoring stretch in 2023-24.” Switch to a team
  clock and group by team as well. Compare with “Points in Nikola Jokic's
  first 100 career appearances before age 21 from 2015-16 through 2016-17.”
- “Assists per game for LeBron James after reaching 1000 points in 2022-23.”
  Inspect the milestone, the date it supplies and the games after it.
  You can also use “before reaching”, “through reaching” or “from reaching”.
  Try “Points per game for Jordan Goodwin before reaching 207 points in
  2023-24.” Both histories give 40 games. Expand **Possible combinations**
  for the two averages, 4.95 and 5.15, and the dates that go with them.
  The game log shows one possible history and identifies its scope.
- “Which players averaged 25+ points and 7+ assists against top 5 defenses in
  at least 3 seasons from 2018-19 through 2023-24 minimum 5 games per season?”
  Dončić has five such seasons, Young four and Jokić three. Remove the assist
  test to get 15 players. Open the first step to see ties in the defense rankings.

For periods, try “Top 5 bench players by fourth quarter points per game in
2024-25 road wins minimum 15 games include FG% and rebounds.” Wins apply to the
final game. The minimum counts fourth quarters played. Or use “Top 5 players by
fourth quarter eFG% in wins after losing the third quarter in 2024-25 minimum
35 FGA.” Inspect the qualifying team games and fourth-quarter shooting totals
separately. Compare “Top 3 teams per quarter by average points in 2024-25”
with “Top 5 increases in points per game from the first quarter to the fourth
quarter in the 2025-26 playoffs minimum 10 games each.”

A later correction to the final box score can leave the affected period
unknown. When the source flags this, the answer card and shared image
keep the warning even if the ranking is settled.

For an uncertain period credit, try “Houston second quarter field goal
attempts in 2025-26.” The 82 periods are confirmed. The total is bounded at
1,837–1,838 and the average at 22.40–22.41. Open the game log to inspect the
disputed credit in game 0022500792.

The rebuilt sample and the [local three-game replay](development.md#reproduce-the-action-sample-offline)
have checked shot and clutch records. Try “Top 5 players
by total corner threes in games 0022500003 0022500622 and 0022500726 include
3P% and attempts.” Change it to “Top 5 players by assisted corner threes by
shooter and passer in games 0022500003 0022500622 and 0022500726.” Passers
receive credit on makes only. The data cannot establish attempts by passer.
Open a pair to inspect the plays, then export the page to retain each action
number. A clutch filter checks the margin before the play (at most five
points) with 5:00 or less left in Q4 or any overtime. Inspection shows the
score before and after the play. See [which seasons and games are covered](data.md#records-within-a-game).

Choose a step above the result to see its full table. Select a row to see
the records and links to earlier groups. The sample details explain exclusions,
unmatched groups, units and minimums. A position or a list of names can be
confirmed even when a value has a range. A partial table keeps the requested
cutoff. When only one displayed player could fall outside it, a complete
board can show that player's possible ranks and any potential entrants.
If a corrected credit cannot be assigned to a specific period,
the table can show a range of attempts and a range of percentages.
CSV leaves the exact value blank and JSON returns null. Saved searches rerun
on current data. Links retain the generation and resolved analysis.
Check the indicated step, sort order and row scope before exporting.
See [definitions](statistics.md#comparisons-and-time-windows).

## What counts as a completed answer

- Preserve the subject, opponent, statistic, competition, time, conditions,
  grouping and order. Ask for clarification when different readings matter.
  Unsupported clauses remain visible. During an update, keep the previous
  answer distinct from the pending question.
- Show the source cutoff, units, sample, qualification minimum, ties and
  exclusions. A partial answer can help explore the available evidence.
  Missing games can change the order of a leaderboard.
- Separate a valid zero from an unavailable measurement. An unsupported
  question remains unanswered. Keep the input through clarification, service
  failures and timeouts.
- Verify answers against source arithmetic or independent examples. See the
  [basketball rules and coverage](statistics.md), [data guide](data.md) and
  [release checks](development.md).

The product covers search and saved questions. Player profiles, salary and trade
tools, scouting and simulations are outside this release.
