""" "How many consecutive games has Curry made a three" (2026-12-09).

"a three" / "a 3" read no condition: the streak question went to a plain
game list. It now means at least one three, as "1+ threes" does. Expected
counts come from the fixture with pandas.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query,route",
    [
        ("how many consecutive games has curry made a three", "player_streak_finder"),
        ("how many games in a row has curry made a 3", "player_streak_finder"),
        ("curry consecutive games with a three", "player_streak_finder"),
        ("curry longest streak of games with a made three", "player_streak_finder"),
        ("curry hit a three pointer in 10 straight games", "player_streak_finder"),
        ("curry games with a made three", "player_game_finder"),
    ],
)
def test_a_three_is_at_least_one_three(query, route):
    parsed = parse_query(query)
    kwargs = parsed["route_kwargs"]
    assert parsed["route"] == route
    # The streak reader's own "made_three" condition is the same thing.
    assert kwargs.get("special_condition") == "made_three" or (
        kwargs["stat"],
        kwargs["min_value"],
    ) == ("fg3m", 1.0)


@pytest.mark.parametrize(
    "query",
    ["how many consecutive games has curry made a three", "curry consecutive games with a three"],
)
def test_same_streak_as_one_plus_threes(query):
    a = execute_natural_query(query)
    b = execute_natural_query("curry longest streak of 1+ threes")
    assert a.result_status == b.result_status == "ok"
    # The longest run is the first row of both (its label may say "made_three").
    keys = ("player_name", "streak_length", "start_date", "end_date")
    rows = [x.result.to_dict()["sections"]["streak"][0] for x in (a, b)]
    assert [rows[0][k] for k in keys] == [rows[1][k] for k in keys]


def test_game_count_matches_the_fixture():
    games = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    expected = int(((games["player_name"] == "Stephen Curry") & (games["fg3m"] >= 1)).sum())
    result = execute_natural_query("curry games with a made three 2025-26")
    rows = result.result.to_dict()["sections"]["finder"]
    assert expected and len(rows) == expected


def test_did_he_make_a_three_last_game_is_a_yes_no_check():
    notes = parse_query("did curry make a three last game").get("notes") or []
    assert any(n.startswith("yes_no_last_game") and '"fg3m"' in n for n in notes)


@pytest.mark.parametrize(
    "query",
    ["lakers games with a three point lead", "curry had a 3 game streak"],
)
def test_other_threes_are_not_a_made_three(query):
    assert parse_query(query)["route_kwargs"].get("stat") != "fg3m"
