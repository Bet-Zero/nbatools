"""Independently worded searches must preserve the unit and group of every condition."""

import pytest

from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret


def ask(words):
    fields, _ = interpret(
        words + " in 2025–26", resolver={"lee": 1, "jay blue": 2, "blue": 2, "avery": 3}.get
    )
    assert Page(request=resolved_request(fields)).request == fields
    return fields


def test_separate_games_or_conditional_splits():
    log = ask("Lee game by game stats in losses")
    assert log.calculation == "games" and log.steps[0].wl == "L"
    assert ask("Lee scoring splits home vs away").group_by == "player_venue"
    scoring = ask("Lee made threes per game in wins and losses")
    assert scoring.groups == ("player", "outcome")
    assert (scoring.metric, scoring.calculation) == ("fg3m", "average")
    assert ask("How much did Lee's PPG change with Jay Blue compared to without him") == ask(
        "Lee PPG with and without Blue"
    )
    q = ask("Lee FG% without Blue when Avery also sat")
    assert [(s.player_id, s.state) for s in q.steps] == [(2, "without"), (3, "without")]


def test_opposing_status_requires_opposing_roster_and_consistent_identity():
    (meetings,) = ask("Lee vs Jay Blue stats when they played each other").stages
    assert meetings.opposed and meetings.player_ids == (1, 2)
    out, met, pair = ask("Lee RPG in games against Blue vs games when Jay Blue was out").stages
    assert out.player_ids == met.player_ids == (1,)
    assert out.steps[0].side == met.steps[0].side == "opponent"
    assert out.steps[0].player_id == met.steps[0].player_id == 2
    assert (out.steps[0].state, met.steps[0].state) == ("missed", "with")
    assert pair.compute[0].args == ("played.avg_reb", "out.avg_reb")
    with pytest.raises(Clarification):
        ask("Lee PPG against Blue vs games when Avery was out")


def test_winning_record_shooting_and_margin_are_three_distinct_populations():
    q = ask("Which teams were undefeated when shooting 50 percent or better")
    assert q.subject == "team" and q.analysis.measures == ("win_pct", "wins", "losses")
    assert (q.steps[0].stat, q.steps[0].min_value) == ("fg_pct", 0.5)
    assert (q.analysis.having[0].op, q.analysis.having[0].value) == ("eq", 1)
    q = ask("Which teams went winless when shooting 25% or worse from 3")
    assert (q.steps[0].stat, q.steps[0].max_value) == ("fg3_pct", 0.25)
    assert q.analysis.having[0].value == 0
    pair = ask(
        "When a team hit at least 5 more three pointers than their opponent "
        "but got outrebounded, what was their record"
    ).matchup
    assert (pair.stat, pair.margin, pair.lose, pair.denominator) == ("fg3m", 5, "reb", "eligible")
    assert ask("What's the league average true shooting percentage").group_by == "all"


def test_presence_of_event_versus_count_of_games_with_event():
    q = ask("Who recorded the most double-doubles")
    assert (q.metric, q.calculation, q.rank) == ("double_double", "total", "desc")
    q = ask("List all players with at least ten triple doubles")
    assert q.calculation == "count" and q.minimum == 10
    assert (q.steps[0].stat, q.steps[0].min_value) == ("triple_double", 1)
    q = ask("longest active 3PM streak")
    assert q.sequence == "current" and q.rank == "desc"
    assert (q.steps[0].stat, q.steps[0].min_value) == ("fg3m", 1)


def test_ratios_use_totals_and_minutes_are_not_game_filters():
    assert ask("Lee AST/TO") == ask("Lee assist to turnover ratio")
    (q,) = ask("Who had the best assist-to-turnover ratio, min 20 games").stages
    assert q.rank.column == "ratio" and q.minimums[0].minimum == 20
    assert q.compute[0].op == "ratio" and q.compute[0].args == ("total_ast", "total_tov")
    (q,) = ask("Top 5 players in blocks per 36 minutes with at least 500 minutes").stages
    assert q.rank.top == 5 and q.rank.column == "scaled"
    assert q.compute[0].args == ("total_blk", "total_minutes")
    assert q.compute[1].args == ("per_minute", 36)
    assert q.having[0].column == "total_minutes" and q.having[0].value == 500
    assert not q.steps


def test_game_count_limits_and_rate_attempts_are_post_aggregation():
    q = ask("Top 5 in made threes with fewer than 10 games")
    assert q.analysis.measures == ("total_fg3m", "games")
    assert q.analysis.top == 5 and q.analysis.rank_by == "total_fg3m"
    assert [(t.column, t.op, t.value) for t in q.analysis.having] == [("games", "lt", 10)]
    for rate, attempts in (("FG%", "avg_fga"), ("FT%", "avg_fta"), ("3P%", "avg_fg3a")):
        q = ask(f"Who shot the highest {rate} on at least 4 attempts a game and at least 50 games")
        assert q.analysis.measures[0] == q.analysis.rank_by
        assert not q.steps and q.analysis.minimums[0].minimum == 50
        assert [(t.column, t.op, t.value) for t in q.analysis.having] == [(attempts, "ge", 4)]
    with pytest.raises((Clarification, Unsupported)):
        ask("Who shot the highest FT% on at least 4 FGA per game")


def test_rank_and_minimum_have_independent_peer_scopes():
    q = ask("Which players had the most points per game in losses, min 5 games, for each team")
    assert q.groups == ("player", "team") and q.analysis.within == ("team",)
    assert q.analysis.top == 1 and q.analysis.rank_by == "avg_pts"
    assert q.steps[0].wl == "L" and q.analysis.minimums[0].by == q.groups
    q = ask(
        "Top 10 players by scoring average in the last ten games with minimum 35 minutes per game"
    )
    assert len(q.steps) == 1 and q.steps[0].last == 10
    assert q.analysis.rank_by == "avg_pts" and q.analysis.top == 10
    assert [(t.column, t.op, t.value) for t in q.analysis.having] == [("avg_minutes", "ge", 35)]


def test_explicit_group_alternatives_preserve_precedence_and_units():
    (q,) = ask(
        "Who averaged at least 25 points or at least 10 rebounds and 50%+ FG% "
        "in wins minimum 20 games rank by APG"
    ).stages
    assert q.steps[0].wl == "W" and q.minimums[0].minimum == 20
    assert q.rank.column == "avg_ast"
    assert q.measures == ("avg_pts", "avg_reb", "fg_pct", "avg_ast")
    both, either = q.compute
    assert [(t.column, t.value) for t in both.tests] == [("avg_reb", 10), ("fg_pct", 0.5)]
    assert [(t.column, t.value) for t in either.tests] == [("avg_pts", 25), (both.id, 2)]
    assert q.having[0].column == either.id and q.having[0].value == 1
    (changed,) = ask(
        "Who averaged (25+ points or 10+ rebounds) and at least 50% FG% in at least 50 games"
    ).stages
    either, both = changed.compute
    assert changed.minimums[0].minimum == 50
    assert [t.column for t in either.tests] == ["avg_pts", "avg_reb"]
    assert [(t.column, t.value) for t in both.tests] == [(either.id, 1), ("fg_pct", 0.5)]
    assert changed.having[0].value == 2
    with pytest.raises(Clarification):
        ask("Who averaged at least 25 points or 10 rebounds in at least 50 games")
