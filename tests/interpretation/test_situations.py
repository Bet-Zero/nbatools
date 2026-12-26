import pytest

from nbatools.interpretation import Clarification, translate


def ask(text):
    return translate(text, resolver={"luka": 1}.get)


@pytest.mark.parametrize(
    ("phrase", "step"),
    [
        ("on back-to-backs", {"stat": "rest", "max_value": 0}),
        ("b2b", {"stat": "rest", "max_value": 0}),
        ("vs teams on a back-to-back", {"owner": "opponent", "stat": "rest", "max_value": 0}),
        ("on two days of rest", {"stat": "rest", "min_value": 2, "max_value": 2}),
        ("with 2+ days rest", {"stat": "rest", "min_value": 2}),
        ("with a rest advantage", {"stat": "rest_advantage", "min_value": 0, "strict_min": True}),
        (
            "with a schedule disadvantage",
            {"stat": "rest_advantage", "max_value": 0, "strict_max": True},
        ),
        ("in one-possession games", {"stat": "abs_margin", "max_value": 3}),
        ("in close games", {"stat": "abs_margin", "max_value": 5}),
        ("in blowout games", {"stat": "abs_margin", "min_value": 15}),
        ("non-close games", {"stat": "abs_margin", "min_value": 5, "strict_min": True}),
        (
            "excluding close games",
            {"op": "not", "conditions": ({"stat": "abs_margin", "max_value": 5},)},
        ),
    ],
)
def test_schedule_and_final_margin(phrase, step):
    q = ask(f"Lakers record {phrase} in 2025–26")
    assert q.calculation == "record" and q.subject == "team" and len(q.steps) == 1
    assert q.steps[0].model_dump(exclude_defaults=True) == step


@pytest.mark.parametrize(
    ("phrase", "step"),
    [
        ("against winning teams", {"stat": "standing_pct", "min_value": 0.5, "strict_min": True}),
        (
            "against teams that finished with a winning record",
            {"stat": "standing_pct", "min_value": 0.5, "strict_min": True},
        ),
        (
            "vs opponents with losing records",
            {"stat": "standing_pct", "max_value": 0.5, "strict_max": True},
        ),
        ("vs sub-.500 teams", {"stat": "standing_pct", "max_value": 0.5, "strict_max": True}),
        ("vs .500 teams", {"stat": "standing_pct", "min_value": 0.5, "max_value": 0.5}),
        ("vs .500+ teams", {"stat": "standing_pct", "min_value": 0.5}),
        ("vs teams .500 or better", {"stat": "standing_pct", "min_value": 0.5}),
        ("vs teams at or below .500", {"stat": "standing_pct", "max_value": 0.5}),
        (
            "against teams with winning records when they played",
            {"stat": "pregame_pct", "min_value": 0.5, "strict_min": True},
        ),
        (
            "against teams with a losing record entering the game",
            {"stat": "pregame_pct", "max_value": 0.5, "strict_max": True},
        ),
        ("vs teams over .500", {"stat": "standing_pct", "min_value": 0.5, "strict_min": True}),
        ("against teams .500 or worse", {"stat": "standing_pct", "max_value": 0.5}),
        (
            "against teams at or above .500 entering the game",
            {"stat": "pregame_pct", "min_value": 0.5},
        ),
        (
            "vs teams below .500 at tipoff",
            {"stat": "pregame_pct", "max_value": 0.5, "strict_max": True},
        ),
        (
            "against opponents with a pregame winning percentage of at least 50%",
            {"stat": "pregame_pct", "min_value": 0.5},
        ),
        ("against top 3 division teams", {"stat": "division_rank", "max_value": 3}),
        ("vs teams ranked top 5 in their conference", {"stat": "conference_rank", "max_value": 5}),
    ],
)
def test_quality_basis_is_explicit_and_opponent_rank_is_not_a_display_limit(phrase, step):
    q = ask(f"Luka average assists {phrase} in 2025–26")
    assert q.metric == "ast" and q.player_ids == (1,) and q.limit is None
    assert q.steps[0].model_dump(exclude_defaults=True) == {"owner": "opponent", **step}


def test_national_broadcast_and_league_game_counts_use_games_once():
    q = ask("How many nationally televised games in 2026–27?")
    assert q.steps[0].field == "national_tv" and q.steps[0].value == "yes"
    assert q.subject == "team" and q.group_by == "all" and q.calculation == "distinct_games"
    assert ask("How many games went to overtime in 2025-26?").calculation == "distinct_games"
    q = ask("Luka points per game on national TV")
    assert q.subject == "player" and q.steps[0].field == "national_tv"
    with pytest.raises(Clarification):
        ask("Luka PPG against top 10 teams")


def test_explicit_margin_units_and_game_percentages_do_not_change_grain():
    q = ask("How many games did Luka win by five points?")
    bound = q.steps[1]
    assert bound.stat == "abs_margin" and bound.min_value == bound.max_value == 5
    q = ask("Lakers record in games decided by 5 points or fewer")
    assert q.steps[0].stat == "abs_margin" and q.steps[0].max_value == 5
    q = ask("Luka points in wins with FG% over .500")
    assert q.steps[1].stat == "fg_pct" and q.steps[1].min_value == 0.5


def test_close_games_can_be_qualified_by_venue():
    q = ask(
        "Which teams had the best defensive rating in close road games in November 2026, minimum two games?"
    )
    assert q.rank == "asc" and q.minimum == 2 and q.metric == "def_rating"
    assert q.steps[0].stat == "abs_margin" and q.steps[1].venue == "away"


def test_final_game_margin_is_independent_of_period_credits():
    q = ask("Who scored the most total third quarter points in close games in 2024–25?")
    assert q.period == "Q3" and q.metric == "pts" and q.calculation == "total"
    assert q.steps[0].stat == "final_abs_margin" and q.steps[0].max_value == 5
    q = ask("Luka first half points in wins by at least ten points")
    assert q.period == "H1" and q.steps[0].wl == "W"
    assert q.steps[1].stat == "final_abs_margin" and q.steps[1].min_value == 10
    q = ask("Luka first half points with absolute margin under 5")
    assert q.period == "H1" and q.steps[0].stat == "abs_margin"


def test_compound_exclusion_preserves_a_single_boolean_scope():
    q = ask("Luka total points excluding home wins")
    (exclude,) = q.steps
    (group,) = exclude.conditions
    assert exclude.op == "not" and group.op == "and"
    assert group.conditions[0].venue == "home" and group.conditions[1].wl == "W"
    q = ask("Denver record excluding overtime road games")
    assert q.period is None and q.steps[0].op == "not"
    (group,) = q.steps[0].conditions
    assert group.conditions[0].stat == "overtimes" and group.conditions[1].venue == "away"
    q = ask("Denver record except in close home losses")
    assert len(q.steps) == 1 and q.steps[0].op == "not"
    (group,) = q.steps[0].conditions
    assert group.op == "and" and len(group.conditions) == 3
    assert group.conditions[0].stat == "abs_margin" and group.conditions[2].wl == "L"
    q = ask("Luka total points excluding (home or losses)")
    assert q.steps[0].op == "not" and q.steps[0].conditions[0].op == "or"


def test_a_finished_record_cannot_also_be_a_pregame_record():
    with pytest.raises(Clarification, match="standings"):
        ask("Miami record vs teams that finished over .500 entering the game in 2023-24")
    q = ask(
        "How did the Bucks do against opponents who had winning records at game time in 2023-24?"
    )
    assert q.subject == "team" and q.calculation == "record"
    assert q.steps[0].strict_min and q.steps[0].stat == "pregame_pct"
