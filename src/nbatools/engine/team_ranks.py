"""League win-rate membership from full, reciprocal regular-season results."""

from collections import Counter
from fractions import Fraction

import pandas as pd

from nbatools.data.player_games import CoverageGap
from nbatools.deadlines import remaining_query_work


def _rank(wins, losses, rule):
    # No rank for 0–0. Exact fractions keep e.g. 2/3 tied with 4/6.
    rates = {t: Fraction(wins[t], wins[t] + losses[t]) for t in wins.keys() | losses.keys()}
    order = sorted(rates, key=lambda t: (-rates[t] if rule.order == "desc" else rates[t], t))
    result = {}
    previous = None
    for i, team in enumerate(order, 1):
        if rates[team] != previous:
            rank = i
            previous = rates[team]
        if rank > rule.size:
            break
        result[team] = dict(id=team, rank=rank, wins=wins[team], losses=losses[team])
    return result


def _entering(rows, in_scope, rule):
    """Freeze the whole league at the start of each game date, before adding its finals."""
    won, lost, days = Counter(), Counter(), Counter()
    selected = {}
    missing_prior = 0
    for _, today in rows.groupby("game_date", sort=True):
        remaining_query_work()
        ranked = _rank(won, lost, rule)
        games = list(today[["game_id", "team_id", "opponent_team_id"]].itertuples(index=False))
        if any(game in in_scope for game, _, _ in games):
            days.update(ranked.keys())
        for game, winner, loser in games:
            if game not in in_scope:
                continue
            if not (won[winner] + lost[winner]) or not (won[loser] + lost[loser]):
                missing_prior += 1
            if winner in ranked and loser in ranked:
                for team, opp in [(winner, loser), (loser, winner)]:
                    selected[game, team] = {
                        prefix + key: ranked[side][key]
                        for prefix, side in (("prior_", team), ("opp_prior_", opp))
                        for key in ("rank", "wins", "losses")
                    }
        for _, winner, loser in games:
            won[winner] += 1
            lost[loser] += 1
    members = {t: dict(id=t, days=days[t]) for t in sorted(days)}
    return members, selected, missing_prior


def ranked_group(request, season, verified, bad, in_scope):
    """Keep game limits independent from the full history used for ranking."""
    rule = request.matchup.ranking
    final = rule.clock == "final"
    if final and season.ongoing:
        raise CoverageGap("Final rankings require a completed regular season.")
    through = season.cutoff if final or not request.end_date else request.end_date
    if through > season.cutoff and season.ongoing:
        raise CoverageGap(f"Rankings are verified only through {season.cutoff}.")
    end = pd.Timestamp(through)
    if bad.game_date.le(end).any():
        raise CoverageGap("An unresolved final prevents a safe league ranking.")
    history = verified[verified.game_date.le(end) & verified.wl.eq("W")]
    scope = verified[verified.game_id.isin(in_scope)].copy()
    missing_prior = 0
    if rule.clock == "entering":
        members, meetings, missing_prior = _entering(history, in_scope, rule)
        if meetings:
            ranks = pd.DataFrame.from_dict(meetings, orient="index")
            ranks.index = pd.MultiIndex.from_tuples(ranks.index, names=["game_id", "team_id"])
            scope = scope.join(ranks, on=["game_id", "team_id"], how="inner", validate="one_to_one")
        else:
            scope = scope.iloc[:0]
    else:
        members = _rank(Counter(history.team_id), Counter(history.opponent_team_id), rule)
        if not members:
            raise CoverageGap("No team has a verified result by the ranking date.")
        scope = scope[scope.team_id.isin(members) & scope.opponent_team_id.isin(members)]
    if cell := request.matchup.pair:
        if not set(cell).issubset(members):
            raise CoverageGap("Both teams must belong to the ranked group.")
        members = {t: members[t] for t in cell}
        scope = scope[scope.team_id.isin(cell) & scope.opponent_team_id.isin(cell)]
    return scope, dict(
        members=list(members.values()),
        missing_prior=missing_prior,
        excluded=len(in_scope) - scope.game_id.nunique(),
    )
