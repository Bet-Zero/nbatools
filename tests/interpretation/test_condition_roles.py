"""The same phrase can describe the population, select games or name a measure."""

from datetime import date

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, interpret
from nbatools.interpretation.followup import refine

RESOLVE = {"ari tolland": 8642}.get


def read(text):
    with request_calendar(date(2026, 12, 28)):
        q, notes = interpret(text, resolver=RESOLVE)
    assert Page(request=resolved_request(q)).request == q
    return q, " ".join(notes).lower()


@pytest.mark.parametrize(
    "words,metric,mode,direction",
    [
        ("Which team with a winning record averaged the most points", "pts", "average", "desc"),
        ("Lowest FT% among teams above .500", "ft_pct", "rate", "asc"),
        ("Top 4 teams with winning records by 3P%", "fg3_pct", "rate", "desc"),
        ("APG for teams with a record better than .500", "ast", "average", "desc"),
    ],
)
def test_standings_select_the_population_and_keep_the_measure(words, metric, mode, direction):
    q, notes = read(words + " in 2012-13")
    assert q.groups == ("team",) and (q.metric, q.calculation, q.rank) == (metric, mode, direction)
    (step,) = q.steps
    assert (step.owner, step.stat, step.min_value, step.strict_min) == (
        "team",
        "standing_pct",
        0.5,
        True,
    )
    assert "standing" in notes and "selected games only" not in notes
    if words.startswith("Top"):
        assert q.limit == 4 and q.include_ties


@pytest.mark.parametrize(
    "kind,stat,bounds",
    [
        ("close games", "abs_margin", (None, 5)),
        ("overtime games", "overtimes", (1, None)),
        ("games on back-to-backs", "rest", (None, 0)),
    ],
)
def test_record_in_sample_and_games_played_by_a_population(kind, stat, bounds):
    measured, _ = read(f"Which teams had a losing record in {kind} in 2010-11?")
    (stage,) = measured.stages
    assert stage.measures == ("win_pct", "wins", "losses")
    (cut,) = stage.having
    assert (cut.column, cut.op, cut.value) == ("win_pct", "lt", 0.5)
    ranked, _ = read(f"Which team with a losing record played the most {kind} in 2010-11?")
    assert ranked.groups == ("team",) and ranked.calculation == "count" and ranked.rank == "desc"
    assert ranked.period is None and stage.period is None
    standing, selection = ranked.steps
    assert (standing.owner, standing.stat, standing.max_value, standing.strict_max) == (
        "team",
        "standing_pct",
        0.5,
        True,
    )
    assert (selection.stat, (selection.min_value, selection.max_value)) == (stat, bounds)
    assert stage.steps == (selection,)


def test_record_scope_is_not_changed_by_rank_order_or_a_date():
    q, _ = read("Fewest overtime games by teams at or above .500 in 2011-12")
    assert q.calculation == "count" and q.rank == "asc"
    extra, standing = q.steps
    assert extra.stat == "overtimes" and extra.min_value == 1
    assert standing.stat == "standing_pct" and standing.min_value == 0.5 and not standing.strict_min
    with pytest.raises(Clarification, match="record"):
        read("PPG by teams with a winning record in February 2012")
    explicit, _ = read("February 2012 PPG by teams that finished the season above .500")
    assert explicit.start_date == date(2012, 2, 1)
    assert explicit.steps[0].stat == "standing_pct" and explicit.steps[0].strict_min
    assert explicit.metric == "pts" and explicit.calculation == "average"


@pytest.mark.parametrize("actor", ["Who had the", "Which player had the", ""])
@pytest.mark.parametrize("result,wl", [("wins", "W"), ("losses", "L")])
def test_players_score_points_in_their_results(actor, result, wl):
    stem = f"{actor} most 27-point"
    q, notes = read(f"{stem} {result} in 2013-14")
    assert q == read(f"{stem} games in {result} in 2013-14")[0]
    assert (q.groups, q.calculation, q.rank) == (("player",), "count", "desc")
    points, result_filter = q.steps
    assert (points.stat, points.min_value, points.max_value, result_filter.wl) == (
        "pts",
        27,
        None,
        wl,
    )
    assert "at least" in notes and "margin" not in notes
    playoffs, _ = read(f"{stem} playoff {result} in 2013-14")
    assert playoffs.steps == q.steps and playoffs.season_type == "Playoffs"


def test_named_player_and_named_team_differ_even_with_the_same_number():
    personal, _ = read("How many 8-point wins did Ari Tolland have in 2016-17?")
    assert personal.player_ids == (8642,) and personal.calculation == "count"
    assert personal.steps[0].stat == "pts" and personal.steps[0].min_value == 8
    assert personal.steps[0].max_value is None and personal.steps[1].wl == "W"
    team, notes = read("How many 8-point wins did the Grizzlies have in 2016-17?")
    assert team == read("How many games did Memphis win by exactly 8 in 2016-17?")[0]
    assert team.team_ids == (1610612763,) and team.calculation == "count"
    assert team.steps[0].wl == "W" and team.steps[1].stat == "abs_margin"
    assert "exactly 8" in notes


def test_score_margin_and_uncertain_team_phrase():
    q, notes = read("Which team had the most 127 point losses in 2017-18?")
    assert q.subject == "team" and q.calculation == "count"
    points, loss = q.steps
    assert (points.stat, points.min_value, loss.wl) == ("pts", 127, "L")
    assert "scored" in notes
    margin, _ = read("Which team had the most losses by 127 points in 2017-18?")
    assert margin.steps[1].stat == "abs_margin" and margin.steps[1].min_value == 127
    with pytest.raises(Clarification, match="margin"):
        read("Which team had the most 63-point losses in 2017-18?")
    exact, _ = read("Which team had the most exactly 16-point playoff losses in 2017-18?")
    assert exact.season_type == "Playoffs" and exact.steps[0].wl == "L"
    assert exact.steps[1].stat == "abs_margin"
    assert exact.steps[1].min_value == exact.steps[1].max_value == 16


@pytest.mark.parametrize(
    "phrase,control,wl",
    [
        ("Best win totals", "Teams with the most wins", "W"),
        ("Top 7 road wins leaders", "Top 7 teams by road wins", "W"),
        ("Top 6 loss totals", "Top 6 teams by losses", "L"),
        ("Bottom 4 home losses leaders", "Bottom 4 teams by home losses", "L"),
        ("Top 3 players by win totals", "Top 3 players by wins", "W"),
    ],
)
def test_result_totals_keep_the_ranked_subject(phrase, control, wl):
    q, notes = read(phrase + " in 2011-12")
    assert q == read(control + " in 2011-12")[0]
    assert q.calculation == "count" and q.steps[-1].wl == wl
    assert "game" not in q.groups and "margin" not in notes
    games, _ = read("Top 7 road wins in 2011-12")
    assert games.groups == ("team", "game") and games.limit == 7
    assert games.metric == "margin" and games.steps[-1].wl == "W"


@pytest.mark.parametrize("shots", ["threes", "free throws", "field goals", "3PM", "FG", "shooting"])
def test_shot_line_does_not_supply_a_month_or_an_attempt_floor(shots):
    with pytest.raises(Clarification, match="makes|shooting"):
        read(f"Ari Tolland on 4/13 {shots} in 2015-16")
    q, _ = read("Ari Tolland threes on 4/13 in 2015-16")
    assert q.start_date == q.end_date == date(2016, 4, 13)
    assert not q.steps and q.metric == "fg3m" and q.player_ids == (8642,)


def test_followup_can_keep_the_disclosed_default_but_a_fraction_is_not_a_date():
    prior, _ = read("Ari Tolland rebounds in road losses")
    assert prior.season == "2026-27"
    with request_calendar(date(2026, 12, 28)):
        revised, notes = refine(prior, "on 11/16", resolver=RESOLVE)
        assert revised.start_date == revised.end_date == date(2026, 11, 16)
        assert revised.steps == prior.steps and revised.metric == prior.metric
        assert prior.season in " ".join(notes) and prior.start_date is None
        with pytest.raises(Clarification, match="makes|shooting"):
            refine(prior, "on 4/13 field goals", resolver=RESOLVE)
        with pytest.raises(Clarification, match="year"):
            read("Ari Tolland rebounds on 11/16")


@pytest.mark.parametrize("description", ["back-to-backs", "games on no rest"])
def test_shortened_game_counts_still_rank_teams_by_frequency(description):
    q, _ = read(f"Most {description} by teams with a winning record in 2006-07")
    assert q.groups == ("team",) and q.calculation == "count" and q.rank == "desc"
    assert q.steps[0].stat == "rest" and q.steps[0].max_value == 0
    assert q.steps[1].stat == "standing_pct" and q.steps[1].strict_min


def test_extra_period_and_full_games_keep_their_different_roles():
    regular, _ = read("Which team below .500 had the fewest overtime games in 2008-09?")
    for wording in ("games that went to OT", "games in overtime"):
        assert read(f"Which team below .500 had the fewest {wording} in 2008-09?")[0] == regular
    assert regular.period is None
    assert regular.steps[1].stat == "overtimes" and regular.rank == "asc"
    explicit, _ = read("Which team had the most overtime wins by 6 in 2008-09?")
    q, _ = read("Which team had the most 6-point overtime wins in 2008-09?")
    assert q == explicit and q.steps[-1].stat == "abs_margin"
    assert q.steps[-1].min_value == q.steps[-1].max_value == 6


def test_a_box_condition_does_not_turn_a_record_test_into_a_season_filter():
    q, _ = read("Teams with a winning record when they allowed under 93 points in 2008-09")
    (stage,) = q.stages
    assert stage.having[0].column == "win_pct" and stage.having[0].op == "gt"
    (opp,) = stage.steps
    assert (opp.stat, opp.owner, opp.max_value, opp.strict_max) == ("pts", "opponent", 93, True)
    with pytest.raises(Clarification, match="record"):
        read(
            "Teams with a winning record against Indiana that played the most close games in 2008-09"
        )


def test_ranking_by_playoff_results_and_against_a_population():
    q, _ = read("Top 8 playoff victory totals in 2007-08")
    assert q.season_type == "Playoffs" and q.groups == ("team",)
    assert q.calculation == "count" and q.limit == 8 and q.rank == "desc"
    (result,) = q.steps
    assert result.wl == "W"
    q, _ = read("Top 8 wins leaders against teams below .500 in 2007-08")
    assert q.groups == ("team",) and q.steps[0].wl == "W"
    assert q.steps[1].owner == "opponent" and q.steps[1].stat == "standing_pct"
    assert q.steps[1].strict_max and q.steps[1].max_value == 0.5
    with pytest.raises(Clarification, match="most losses"):
        read("Best loss totals in 2007-08")


def test_named_club_leaders_count_player_appearances_but_named_club_seasons_count_games():
    leaders, _ = read("Top 8 Pacers wins leaders in 2015-16")
    seasons, _ = read("Top 8 Pacers win totals by season")
    for q in leaders, seasons:
        assert q.team_ids == (1610612754,) and q.calculation == "count"
        assert q.steps[0].wl == "W" and q.rank == "desc" and q.limit == 8
    assert leaders.groups == ("player",) and seasons.groups == ("team", "season")


def test_a_fraction_can_qualify_either_the_record_or_the_shooting_percentage():
    filtered, _ = read("Teams with a record below .500 FG% in 2009-10")
    assert filtered.metric == "fg_pct" and filtered.calculation == "rate"
    (standing,) = filtered.steps
    assert (standing.stat, standing.max_value, standing.strict_max) == ("standing_pct", 0.5, True)
    shooting, _ = read("Teams below .500 FG% in 2009-10")
    assert not shooting.steps
    (test,) = shooting.analysis.having
    assert (test.column, test.op, test.value) == ("fg_pct", "lt", 0.5)


def test_result_size_limits_the_stat_board_and_never_becomes_a_box_filter():
    q, _ = read("Bottom 7 PPG teams with winning records in 2009-10")
    assert q == read("Bottom 7 teams above .500 by points per game in 2009-10")[0]
    assert (q.rank, q.limit, q.calculation) == ("asc", 7, "average")
    (condition,) = q.steps
    assert condition.stat == "standing_pct" and condition.strict_min
