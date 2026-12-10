"""Stat slang and "N stat N stat" runs keep every condition (2026-12-09).

"lebron 30 piece and 10 boards" kept only the rebounds: "piece" was not read
as points, and the condition list didn't know "boards". "lebron 30 points 10
rebounds", with no "and" and no "games", also kept only the rebounds. They
now read as "games with 30 points and 10 rebounds". Expected rows are counted
with pandas from the fixture.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _player_games(name: str, season: str = "2025-26"):
    games = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
    return games[games["player_name"] == name]


def _conditions(query: str) -> list[tuple[str, float]]:
    kwargs = parse_query(query)["route_kwargs"]
    conditions = kwargs.get("conditions") or [
        {"stat": kwargs.get("stat"), "min_value": kwargs.get("min_value")}
    ]
    return [(c["stat"], c["min_value"]) for c in conditions]


@pytest.mark.parametrize(
    "query,expected",
    [
        ("lebron 30 piece and 10 boards", [("pts", 30.0), ("reb", 10.0)]),
        ("lebron 30 points and 10 boards", [("pts", 30.0), ("reb", 10.0)]),
        ("lebron 30 points and ten boards", [("pts", 30.0), ("reb", 10.0)]),
        ("lebron 30 points 10 rebounds", [("pts", 30.0), ("reb", 10.0)]),
        ("lebron 20 points 10 assists", [("pts", 20.0), ("ast", 10.0)]),
        ("lebron 20 points 10 dimes", [("pts", 20.0), ("ast", 10.0)]),
        ("jokic 10 boards 10 dimes games", [("reb", 10.0), ("ast", 10.0)]),
        (
            "jokic 20 points 10 rebounds 10 assists this season",
            [("pts", 20.0), ("reb", 10.0), ("ast", 10.0)],
        ),
        ("lebron 30 points 10 rebounds vs celtics", [("pts", 30.0), ("reb", 10.0)]),
        # A season after the run doesn't cut its last condition.
        (
            "jokic 20 points 10 boards 10 dimes 2024-25",
            [("pts", 20.0), ("reb", 10.0), ("ast", 10.0)],
        ),
        (
            "jokic games with 20 points, 10 rebounds and 10 assists 2024-25",
            [("pts", 20.0), ("reb", 10.0), ("ast", 10.0)],
        ),
        (
            "lebron 30 points 10 rebounds 5 assists in 2024-25",
            [("pts", 30.0), ("reb", 10.0), ("ast", 5.0)],
        ),
        ("lebron 30 piece games", [("pts", 30.0)]),
        ("lebron thirty piece games", [("pts", 30.0)]),
        ("lebron 40-burger", [("pts", 40.0)]),
        ("lebron 30+ piece games", [("pts", 30.0)]),
        ("curry 3 swipes games", [("stl", 3.0)]),
        ("lebron games with 10+ boards", [("reb", 10.0)]),
    ],
)
def test_every_condition_is_kept(query, expected):
    assert _conditions(query) == expected


@pytest.mark.parametrize(
    "query",
    [
        # Not a score: one digit, or a game count.
        "lebron games with a 3 piece",
        "lebron 30 points 10 games",
        "lebron 30 points last 10 games",
    ],
)
def test_other_numbers_are_not_conditions(query):
    stats = [stat for stat, _ in _conditions(query)]
    assert stats.count("pts") <= 1 and "reb" not in stats and "ast" not in stats


@pytest.mark.parametrize(
    "query,player,bounds",
    [
        ("lebron 30 piece and 10 boards", "LeBron James", {"pts": 30, "reb": 10}),
        ("lebron 20 points 10 assists", "LeBron James", {"pts": 20, "ast": 10}),
        ("lebron 25 piece 8 boards", "LeBron James", {"pts": 25, "reb": 8}),
    ],
)
def test_rows_match_the_fixture(query, player, bounds):
    games = _player_games(player)
    mask = True
    for stat, floor in bounds.items():
        mask = mask & (games[stat] >= floor)
    expected = int(mask.sum())
    result = execute_natural_query(query)
    assert result.result_status in {"ok", "no_result"}, (query, result.result_reason)
    rows = result.result.to_dict()["sections"].get("finder", []) if expected else []
    assert len(rows) == expected


@pytest.mark.parametrize(
    "text",
    [
        # A bound word or a trailing "or fewer" belongs to the list reader,
        # which keeps it; the space-joined run must not read it as a floor.
        "under 10 points 10 rebounds 5 assists",
        "30 points 5 turnovers or fewer",
        # An "or" that is not "or more" is not the run's floor.
        "lebron 30 points 10 rebounds or 5 assists",
        "lebron 30 points or fewer 10 rebounds",
        "30 points 5 turnovers max",
        "at least 30 points 10 rebounds",
        # Capped: "to" before, "and under" after.
        "lebron limited to 10 points 5 rebounds",
        "lebron up to 30 points 10 rebounds",
        "lebron held to 10 points 5 rebounds",
        "lebron 20 points 5 rebounds and under",
        "lebron 20 points 5 rebounds and fewer",
        "lebron 20 points 5 rebounds and below",
        # The other side's line: the opponent readers keep it.
        "lakers allowed 110 points 45 rebounds",
        "lakers gave up 110 points 45 rebounds",
        "lakers conceded 120 points 50 rebounds",
        "lakers opponent 120 points 50 rebounds",
        "lakers opponents 120 points 50 rebounds",
        "lakers held teams to 100 points 40 rebounds",
    ],
)
def test_space_joined_run_leaves_bounds_to_the_list_reader(text):
    from nbatools.commands._occurrence_route_utils import _chain_conditions

    assert _chain_conditions(text) is None


@pytest.mark.parametrize(
    "query",
    [
        "lebron vs top teams 25 points 8 rebounds",
        "lebron against top teams 25 points 8 rebounds",
        "lebron 25 points 8 rebounds vs top teams",
        "lebron vs top teams games with 25 points 8 rebounds",
        "lebron vs top opponents 25 points 8 rebounds",
        "lebron vs top teams 25 points and 8 rebounds",
    ],
)
def test_top_teams_is_his_opponent_filter_not_a_league_board(query):
    # Answered a league board without LeBron.
    parsed = parse_query(query)
    kwargs = parsed["route_kwargs"]
    assert parsed["route"] == "player_game_finder"
    assert kwargs["player"] == "LeBron James"
    assert kwargs["opponent_quality"]["surface_term"] == "top teams"
    assert _conditions(query) == [("pts", 25.0), ("reb", 8.0)]


@pytest.mark.parametrize(
    "query,expected",
    [
        # A season span before the run is not a cap.
        ("lebron from 2023-24 to 2024-25 30 points 10 rebounds", [("pts", 30.0), ("reb", 10.0)]),
        # Upward words after the run are the floor it already reads.
        ("lebron 30 points 10 rebounds and up", [("pts", 30.0), ("reb", 10.0)]),
        ("lebron 20 points 5 rebounds minimum", [("pts", 20.0), ("reb", 5.0)]),
        # "or more" too (it kept only the rebounds).
        ("lebron 30 points 10 rebounds or more", [("pts", 30.0), ("reb", 10.0)]),
        ("lebron 30 points 10 rebounds or better", [("pts", 30.0), ("reb", 10.0)]),
        (
            "lebron 30 points 10 rebounds or more this season",
            [("pts", 30.0), ("reb", 10.0)],
        ),
        # Each item may carry its own "or more" (it kept only the rebounds).
        ("lebron 30 points or more 10 rebounds or more", [("pts", 30.0), ("reb", 10.0)]),
        ("lebron 30 points or more 10 rebounds", [("pts", 30.0), ("reb", 10.0)]),
    ],
)
def test_spans_and_floor_words_keep_the_run(query, expected):
    assert _conditions(query) == expected
