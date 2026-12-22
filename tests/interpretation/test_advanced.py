import pytest

from nbatools.interpretation import Clarification, Unsupported, translate


def ask(text):
    return translate(text, resolver={"luka": 1, "jokic": 2}.get)


@pytest.mark.parametrize(
    ("measure", "metric"),
    [
        ("usage rate", "usg_pct"),
        ("USG%", "usg_pct"),
        ("assist percentage", "ast_pct"),
        ("rebound rate", "reb_pct"),
        ("turnover percentage", "tov_pct"),
    ],
)
def test_player_rates_preserve_filtered_sample(measure, metric):
    q = ask(f"Jokic {measure} in wins with at least 12 assists in 2025–26")
    assert q.subject == "player" and q.metric == metric and q.calculation == "rate"
    assert q.steps[0].wl == "W" and q.steps[1].min_value == 12


@pytest.mark.parametrize(
    ("measure", "metric", "rank"),
    [
        ("best offensive rating", "off_rating", "desc"),
        ("best defensive rating", "def_rating", "asc"),
        ("highest defensive rating", "def_rating", "desc"),
        ("lowest net rating", "net_rating", "asc"),
        ("highest pace", "pace", "desc"),
    ],
)
def test_ratings_use_the_team_subject(measure, metric, rank):
    q = ask(f"{measure} in wins in 2026–27")
    assert q.subject == "team" and q.metric == metric and q.calculation == "rate"
    assert q.rank == rank and q.steps[0].wl == "W"


@pytest.mark.parametrize(
    ("name", "period"),
    [
        ("first quarter", "Q1"),
        ("2nd quarter", "Q2"),
        ("Q3", "Q3"),
        ("fourth quarter", "Q4"),
        ("first half", "H1"),
        ("2H", "H2"),
        ("overtime", "OT"),
    ],
)
def test_period_selection_changes_the_unit_not_the_final_result(name, period):
    q = ask(f"Jokic total points in the {name} in wins in 2025-26")
    assert q.period == period and q.metric == "pts" and q.calculation == "total"
    assert q.steps[0].wl == "W"


def test_overtime_boxes_and_whole_games_are_distinct():
    q = ask("Lakers overtime points in 2025–26")
    assert q.period == "OT" and not q.steps and q.subject == "team"
    q = ask("Lakers total points in overtime games in 2025–26")
    assert q.period is None and q.steps[0].stat == "overtimes" and q.steps[0].min_value == 1
    q = ask("Lakers record in double overtime games")
    assert q.period is None and q.steps[0].min_value == q.steps[0].max_value == 2


@pytest.mark.parametrize(
    "text",
    [
        "Luka offensive rating in wins",
        "Jokic assists when team usage was above 30%",
        "Jokic assists with 105+ offensive rating",
        "Denver record with usage rate above 20%",
        "Denver pace with offensive rating over 120%",
        "Luka pace and field goals in 2025-26",
        "Jokic points in the first and fourth quarters",
        "Jokic points in Q1 and Q4",
        "Luka points in the second half of the season",
    ],
)
def test_incompatible_scope(text):
    with pytest.raises((Unsupported, Clarification)):
        ask(text)


def test_explicit_ids_keep_game_leading_zeros_and_determine_the_default_scope():
    q = ask("Player ID 1626168 total rebounds in overtime in game ID 0022400143")
    assert q.player_ids == (1626168,) and q.game_ids == ("0022400143",)
    assert q.season == "2024-25" and q.period == "OT"
    q = ask("Team ID 1610612741 record vs team ID 1610612762 in games 0049600088 and 0049600087")
    assert q.season_type == "Playoffs" and q.season == "1996-97"
    assert q.team_ids == (1610612741,) and q.opponent_ids == (1610612762,)
    assert q.game_ids == ("0049600088", "0049600087")
    q = ask("Denver record without player #203999 in 2025-26")
    assert q.steps[0].player_id == 203999 and q.steps[0].state == "without"


@pytest.mark.parametrize(
    "words",
    [
        "in December 2025 in game 0022400143",
        "in games 0022400143 and 0042400412",
        "in the playoffs in game 0022400143",
        "in game 00224001434",
        "in game 0052400101",
        "for team ID 9999999999",
    ],
)
def test_invalid_ids_or_conflicting_scope(words):
    with pytest.raises(Clarification):
        ask(f"Luka points {words}")


@pytest.mark.parametrize(
    "constraint,stat",
    [
        ("at least 20% usage", "usg_pct"),
        ("usage was at least 20", "usg_pct"),
        ("usage of 20% or more", "usg_pct"),
        ("20+ USG%", "usg_pct"),
        ("assist rate >=20%", "ast_pct"),
        ("20%+ rebound rate", "reb_pct"),
        ("turnover percentage of at least 20%", "tov_pct"),
    ],
)
def test_player_game_rates_stay_in_percentage_points(constraint, stat):
    q = ask(f"Jokic assists with {constraint} and FG% above 50%")
    assert q.metric == "ast" and q.calculation == "average"
    assert q.steps[0].stat == stat and q.steps[0].min_value == 20
    assert q.steps[1].stat == "fg_pct" and q.steps[1].min_value == 0.5


def test_advanced_extremes_separate_the_measured_rate_and_eligibility():
    q = ask(
        "Who had the highest single-game usage rate with at least 20% usage, 15+ minutes and opponent offensive rating at least 108?"
    )
    assert q.metric == "usg_pct" and q.calculation == "high" and q.rank == "desc"
    assert [(s.owner, s.stat, s.min_value) for s in q.steps] == [
        ("subject", "usg_pct", 20),
        ("subject", "minutes", 15),
        ("opponent", "off_rating", 108),
    ]
    q = ask(
        "Which teams had the lowest pace in a game with net rating over zero and opponent defensive rating at most 120?"
    )
    assert q.subject == "team" and q.metric == "pace" and q.calculation == "low" and q.rank == "asc"
    assert q.steps[0].min_value == 0 and q.steps[0].strict_min
    assert q.steps[1].owner == "opponent" and q.steps[1].max_value == 120


def test_rating_and_player_rate_thresholds_remain_on_the_named_side():
    q = ask("Jokic total points when his team had an offensive rating over 110")
    assert q.steps[0].owner == "team" and q.steps[0].min_value == 110 and q.steps[0].strict_min
    q = ask("Denver record when Jokic had a usage rate over 25%")
    assert q.steps[0].player_id == 2 and q.steps[0].conditions[0].stat == "usg_pct"
    assert q.steps[0].conditions[0].min_value == 25 and q.steps[0].conditions[0].strict_min
    q = ask("Denver record with net rating above -5 and pace of 98 or more")
    assert [s.min_value for s in q.steps] == [-5, 98]
