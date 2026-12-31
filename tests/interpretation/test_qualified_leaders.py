"""Make the population, unit and ranking grain observable without a data generation."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import BOS, CHI, LAL, NYK
from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret
from nbatools.interpretation.followup import refine


def ask(question):
    with request_calendar(date(2026, 12, 25)):
        request, _ = interpret(question, resolver={"lee": 9}.get)
    assert Page(request=resolved_request(request)).request == request
    return request


def cutoffs(line):
    return [(t.column, t.op, t.value) for t in line.having]


@pytest.mark.parametrize(
    "question,measure,minutes,games",
    [
        ("Highest PPG 2025-26 minimum 1000 minutes", "avg_pts", 1000, 1),
        ("Highest TS% 2025-26 minimum 1000 minutes", "ts_pct", 1000, 1),
        ("Most points per game 2025-26 minimum 1500 minutes", "avg_pts", 1500, 1),
        ("Best TS% in 2025-26 minimum 40 games and 1000 minutes", "ts_pct", 1000, 40),
        ("Highest TS% 2025-26 minimum 1000 total minutes", "ts_pct", 1000, 1),
        ("Lowest turnovers per game 2025-26 min 800 mins and 30 games", "avg_tov", 800, 30),
        ("Highest APG in 2025-26 with 1,000+ minutes", "avg_ast", 1000, 1),
    ],
)
def test_sample_minutes(question, measure, minutes, games):
    q = ask(question)
    assert q.season == "2025-26" and q.groups == ("player",) and not q.steps
    assert q.rank == ("asc" if question.startswith("Lowest") else "desc")
    assert q.analysis.measures == (measure, "total_minutes")
    assert q.analysis.rank_by == measure
    assert cutoffs(q.analysis) == [("total_minutes", "ge", minutes)]
    assert [(m.stat, m.by, m.minimum) for m in q.analysis.minimums] == (
        [("games", ("player",), games)] if games > 1 else []
    )


def test_minutes_together_with_game_filters_and_independent_minimums():
    q = ask(
        "Best FG% in games with 5+ assists, minimum 20 games and 150 attempts and 400 minutes in 2025-26"
    )
    assert q.analysis.rank_by == "fg_pct"
    assert [(f.stat, f.minimum) for f in q.analysis.minimums] == [("games", 20), ("fga", 150)]
    assert cutoffs(q.analysis) == [("total_minutes", "ge", 400)]
    (game,) = q.steps
    assert (game.stat, game.min_value) == ("ast", 5)
    q = ask("Highest PPG 2025-26 minimum 1000 minutes and 20 assists")
    assert cutoffs(q.analysis) == [("total_minutes", "ge", 1000), ("total_ast", "ge", 20)]
    assert q.analysis.rank_by == "avg_pts" and not q.steps
    q = ask("Highest PPG when playing at least 30 minutes in 2018-19")
    assert q.steps[0].stat == "minutes" and q.steps[0].min_value == 30
    assert q.calculation == "average" and q.metric == "pts"
    q = ask("Lee PPG with 25+ minutes in 2018-19")
    assert q.player_ids == (9,) and q.steps[0].stat == "minutes" and q.steps[0].min_value == 25
    q = ask("Highest PPG in 2018-19 minimum 30 minutes per game")
    assert not q.steps and cutoffs(q.analysis) == [("avg_minutes", "ge", 30)]
    assert q == ask("Highest PPG in 2018-19 minimum 30 minutes a game")
    assert q == ask("Highest PPG in 2018-19 minimum 30 MPG")
    for words in (
        "How many games did Lee play 30+ minutes",
        "Highest scoring games minimum 30 minutes",
    ):
        q = ask(words + " 2025-26")
        assert q.steps[0].stat == "minutes" and q.steps[0].min_value == 30


def test_qualifications_keep_the_selected_scope_and_order():
    q = ask("Top 3 Lakers in PPG against Boston 2025-26 minimum 10 minutes")
    assert q.team_ids == (LAL,) and q.opponent_ids == (BOS,)
    assert q.analysis.top == 3 and q.analysis.rank_by == "avg_pts"
    assert cutoffs(q.analysis) == [("total_minutes", "ge", 10)]
    q = ask("Lee assists per game in wins in his last 10 games minimum 180 minutes 2025–26")
    assert q.player_ids == (9,) and q.steps[0].last == 10 and q.steps[1].wl == "W"
    assert cutoffs(q.analysis) == [("total_minutes", "ge", 180)]
    q = ask("Highest PPG in the last ten games with minimum 175 minutes")
    assert q.steps[0].last == 10 and cutoffs(q.analysis) == [("total_minutes", "ge", 175)]
    q = ask("Highest PPG by season from 2022-23 to 2024-25 minimum 1000 minutes")
    assert (q.season, q.end_season, q.groups) == ("2022-23", "2024-25", ("player", "season"))
    assert cutoffs(q.analysis) == [("total_minutes", "ge", 1000)]
    (opening,) = ask("Highest APG in wins in the first 12 games 2025-26 min 200 minutes").stages
    assert opening.window.size == 12 and opening.window.after[0].wl == "W"
    assert not opening.steps and cutoffs(opening) == [("total_minutes", "ge", 200)]


def test_milestones_keep_operators_and_units():
    q = ask("Who had at least 100 steals in 2025-26?")
    assert not q.steps and cutoffs(q.analysis) == [("total_stl", "ge", 100)]
    q = ask("Players with 75+ steals and 60+ blocks in 2022-23")
    assert cutoffs(q.analysis) == [("total_stl", "ge", 75), ("total_blk", "ge", 60)]
    q = ask("Who made at least 150 threes in 2022-23?")
    assert not q.steps and cutoffs(q.analysis) == [("total_fg3m", "ge", 150)]
    q = ask("Who led the league in steals per game with 100+ steals this season?")
    assert q.analysis.rank_by == "avg_stl" and cutoffs(q.analysis) == [("total_stl", "ge", 100)]
    q = ask("Players with 500+ rebounds and 300+ assists in 2025-26")
    assert not q.steps and cutoffs(q.analysis) == [
        ("total_reb", "ge", 500),
        ("total_ast", "ge", 300),
    ]
    q = ask("Who had over 125 assists and at most 40 turnovers for Boston in 2020-21 wins?")
    assert q.team_ids == (BOS,) and q.steps[0].wl == "W"
    assert cutoffs(q.analysis) == [("total_ast", "gt", 125), ("total_tov", "le", 40)]
    reverse = ask("Who had at most 40 turnovers and over 125 assists for Boston in 2020-21 wins?")
    assert reverse.steps == q.steps and cutoffs(reverse.analysis) == cutoffs(q.analysis)[::-1]
    q = ask("Players with 3000+ career rebounds and 2000+ career assists")
    assert q.season < q.end_season == "2026-27"
    assert cutoffs(q.analysis) == [("total_reb", "ge", 3000), ("total_ast", "ge", 2000)]
    q = ask("Players with exactly 12 total blocks in the 2025-26 playoffs")
    assert q.season_type == "Playoffs" and cutoffs(q.analysis) == [("total_blk", "eq", 12)]
    q = ask("2025-26 players with 25+ points per game and 1000+ minutes")
    assert cutoffs(q.analysis) == [("avg_pts", "ge", 25), ("total_minutes", "ge", 1000)]
    q = ask("Highest PPG among players with 200 total assists 2025-26")
    assert q.analysis.rank_by == "avg_pts" and cutoffs(q.analysis) == [("total_ast", "ge", 200)]


def test_count_subjects_after_qualification():
    for question, conditions in (
        ("How many players had 100 blocks in 2025-26?", [("total_blk", "ge", 100)]),
        ("How many players had 85 blocks in 2021-22?", [("total_blk", "ge", 85)]),
        ("How many players had 0 total turnovers in 2022-23?", [("total_tov", "eq", 0)]),
        (
            "How many players played at least 900 minutes in 2017-18?",
            [("total_minutes", "ge", 900)],
        ),
        (
            "How many players averaged 20 PPG 2025-26 min 1000 minutes",
            [("avg_pts", "ge", 20), ("total_minutes", "ge", 1000)],
        ),
        (
            "How many players had 500 points and 150 rebounds in their first 30 games 2025-26?",
            [("total_pts", "ge", 500), ("total_reb", "ge", 150)],
        ),
    ):
        source, count = ask(question).stages
        assert source.groups == ("player",) and not source.rank and not source.steps
        assert cutoffs(source) == conditions
        assert count.source == source.name
        assert (count.metrics[0].op, count.metrics[0].column) == ("distinct", "player")
    source, count = ask("How many teams had over 700 threes in 2024–25?").stages
    assert cutoffs(source) == [("total_fg3m", "gt", 700)] and count.metrics[0].column == "team"
    source, _ = ask(
        "How many players had 100+ assists in games with 20+ minutes in 2025-26?"
    ).stages
    assert cutoffs(source) == [("total_ast", "ge", 100)] and source.steps[0].stat == "minutes"


def test_box_achievements_remain_game_conditions():
    q = ask("How many players had 100 blocks in a single game in 2025-26?")
    assert q.calculation == "distinct_players" and q.steps[0].min_value == 100
    assert q.steps[0].stat == "blk"
    matches, teams = ask("How many teams had 35 assists in one game in 2025-26?").stages
    assert matches.steps[0].stat == "ast" and matches.steps[0].min_value == 35
    assert not matches.having and teams.metrics[0].column == "team"
    q = ask("Players with 25 points 8 rebounds and 6 assists 2018-19")
    assert q.calculation == "count" and [s.stat for s in q.steps] == ["pts", "reb", "ast"]
    q = ask("Who had 12 assists 2018-19?")
    assert q.calculation == "count" and q.steps[0].stat == "ast"
    q = ask("How many players had 10 assists in at least 30 games in 2025-26?")
    assert q.calculation == "distinct_players" and q.minimum == 30
    assert q.steps[0].stat == "ast" and q.steps[0].min_value == 10


@pytest.mark.parametrize(
    "text",
    [
        "Players with 500+ rebounds or 300+ assists in 2025-26",
        "Highest PPG minimum 1000 minutes or 40 games 2025-26",
        "Highest PPG in 2025-26 minimum 500 career minutes",
        "Who had at least 20 assists in 2025-26?",
        "Highest TS% 2025–26 minimum 30 total minutes per game",
        "Who averaged the most points in games with 25+ MPG in 2025-26?",
        "Who averaged the most assists with 20+ total PPG in 2025-26?",
        "Who had at least 100+ steals in 2025-26?",
        "Highest scoring games against Boston 2025-26",
        "Who had the most games with the most points 2025-26?",
    ],
)
def test_conflicting_or_incomplete_qualifications(text):
    with pytest.raises((Clarification, Unsupported)):
        ask(text)


@pytest.mark.parametrize(
    "text,subject,metric,direction",
    [
        ("Highest scoring games", "player", "pts", "desc"),
        ("Highest assist games", "player", "ast", "desc"),
        ("Games with the most assists", "player", "ast", "desc"),
        ("Highest individual rebound performances", "player", "reb", "desc"),
        ("Lowest scoring games in wins", "player", "pts", "asc"),
        ("Highest 3P% games", "player", "fg3_pct", "desc"),
        ("Highest scoring team games", "team", "pts", "desc"),
        ("Lowest scoring games by the Knicks", "team", "pts", "asc"),
    ],
)
def test_rank_performances(text, subject, metric, direction):
    q = ask(text + " in 2025-26")
    assert q.subject == subject and q.groups == (subject, "game")
    assert q.metric == metric and q.rank == direction and q.limit is None
    assert q.calculation == ("rate" if metric == "fg3_pct" else "total")


def test_limits_extremes_and_combined_games():
    full = ask("Highest scoring games in 2025-26")
    top = ask("Top 10 scoring games in 2025-26")
    assert top == full.model_copy(update={"limit": 10, "include_ties": True})
    for words in (
        "Rank players by their highest scoring game",
        "Each player’s highest scoring game",
        "Highest scoring games by each player",
        "Which players had the highest scoring games",
        "Most points in a game",
    ):
        q = ask(words + " 2025-26")
        assert q.groups == ("player",) and q.calculation == "high"
    q = ask("Lowest scoring game for each team 2025-26")
    assert q.groups == ("team",) and q.calculation == "low"
    q = ask("Highest combined scoring games 2025-26")
    assert q.groups == ("game",) and q.metric == "combined_pts"


@pytest.mark.parametrize(
    "phrase,metric",
    [
        ("Scoring leaders", "pts"),
        ("Rebounding leaders", "reb"),
        ("Assist leaders", "ast"),
        ("Leaders in steals", "stl"),
        ("Block leaders", "blk"),
        ("Turnover leaders", "tov"),
    ],
)
def test_leader_units_are_independent_of_eligibility(phrase, metric):
    for words in (phrase, "Rookie " + phrase, phrase + " in losses", phrase + " among starters"):
        q = ask(words + " 2025-26")
        assert (q.subject, q.metric, q.calculation, q.rank) == ("player", metric, "average", "desc")


def test_leaderboard_controls_and_context():
    base = ask("Scoring leaders 2025-26")
    changed, _ = refine(base, "In losses")
    assert changed == ask("Scoring leaders in losses 2025-26")
    qualified = ask("Rebounding leaders in wins minimum 400 minutes 2025-26")
    losses, _ = refine(qualified, "In losses instead")
    assert losses == ask("Rebounding leaders in losses minimum 400 minutes 2025-26")
    assert qualified.steps[0].wl == "W" and losses.steps[0].wl == "L"
    with pytest.raises(Clarification, match="recent games"):
        refine(ask("Assist leaders in the last 10 games 2025-26"), "In losses")
    assert ask("Most points in losses 2025-26").calculation == "total"
    assert ask("Rookie leaders in total points 2025-26").calculation == "total"
    assert ask("Career scoring leaders").calculation == "total"
    assert ask("Steals leaders among starters against Chicago 2025-26").opponent_ids == (CHI,)
    q = ask("Celtics vs Knicks 3P%")
    assert q.subject == "team" and q.team_ids == (BOS,) and q.opponent_ids == (NYK,)
    assert q.season == "2026-27" and q.metric == "fg3_pct" and q.calculation == "rate"
