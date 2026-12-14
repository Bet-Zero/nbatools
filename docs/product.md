# NBA Tools

Ask an NBA statistics question in ordinary English or enter the same conditions
in the compact builder. The answer shows who qualified, which games counted,
how the statistic was measured and where the evidence ends.

**Status** · The [review branch](https://github.com/Bet-Zero/nbatools/tree/codex/nba-tools-review-20261213-production-gate)
includes both search paths and automatic renewal of current-season evidence.
The reviewed snapshot covers 355 finals through December 10, 2026. Updates
and recovery run in isolation. Production is unchanged.

**Next** · Confirm the remaining permissions and free capacity for
[one protected preview](development.md#release-decision). Production activation
requires a separate decision.

## Use the website

1. Try “Who averaged the most points in wins with at least five assists in
   2025–26, minimum 10 such games?” Luka Dončić leads 91 qualifiers at
   35.37 PPG. His 38 games and 1,344 points stay visible while paging his log.
2. Select a name to inspect individual games. Look for the score, the player's
   team that night, the facts behind each filter and any exclusions. Return to
   the same question, page and scroll position.
3. Edit the resolved conditions. Raising five to six leaves 59 players. Exactly
   five leaves nine. Restore the five-assist floor and rank by assists to see Nikola
   Jokić lead at 11.43 APG. For shooting percentages, you can combine floors
   such as “minimum 6 such games and 17 attempts.” The builder also accepts direct IDs.
4. Save the question privately on this browser. History and saved questions
   support rerunning, editing and removal. Pin favorites, export a backup before
   clearing local data and import validated files to move between browsers.
   A saved English “this season” follows the calendar on rerun.
5. Copy a link for a reproducible question. It includes resolved dates and IDs.
   The website checks the data version when reopening the link. Inspect the raw
   answer or export JSON, text or CSV. Check the scope on the export before
   treating a page as the entire log.

## Try stat lines locally

Ask “Which players averaged at least 25 points, 7 rebounds and 7 assists over
50 or more regular-season games in 2024–25? Include shooting percentages and
turnovers.” Open a name for the games. Choose **Edit search** to change a
cutoff, add a road-game filter or rank by assists. Starting from scratch,
choose **Builder → Build a stat line**.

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
In 2002–03 the first nine places are secure. Tenth shows the position on
verified games and a possible range. Change the season to 2008–09. All ten
positions are secure even though one percentage can change. The table,
supporting games and exports distinguish confirmed and provisional results.
A **Verified** game count can increase as appearances are resolved.

Saved stat lines retain their resolved settings, including seasons. Running
one again uses the latest available data. Copy a link for a generation-checked
page or export JSON to preserve the actual answer. These features belong to
the isolated expansion branch and have no production release yet.

## What counts as a completed answer

- Preserve the subject, opponent, statistic, competition, time, conditions,
  grouping and order. Ask for clarification when different readings matter.
  Unsupported clauses remain visible. Editing a question invalidates its old answer.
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
