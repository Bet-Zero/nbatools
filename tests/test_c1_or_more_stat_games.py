"""C1: "30 or more point games" is the floor 30+, as "30+ point games" is.

"most 30 or more point games" ranked points per game instead of counting the
games, and "players with 30 or more point games" / "5 or more three games"
were unrouted. Each now reads as the "30+" wording. A count of games
("players with 3 or more 30 point games") is not touched.
"""

from __future__ import annotations

import pytest

from nbatools.commands.natural_query import parse_query

pytestmark = [pytest.mark.query]


@pytest.mark.parametrize(
    ("asked", "symbol"),
    [
        ("most 30 or more point games 2024-25", "most 30+ point games 2024-25"),
        ("players with 30 or more point games 2024-25", "players with 30+ point games 2024-25"),
        ("players with 5 or more three games 2024-25", "players with 5+ three games 2024-25"),
        ("teams with 120 or more point games 2024-25", "teams with 120+ point games 2024-25"),
        ("lebron 30 or more point games 2024-25", "lebron 30+ point games 2024-25"),
        # Plural "points" before "games" (#802).
        ("most 30 points games 2024-25", "most 30 point games 2024-25"),
        ("players with 30+ points games 2024-25", "players with 30+ point games 2024-25"),
        ("players with 30 or more points games 2024-25", "players with 30+ point games 2024-25"),
        ("lebron 30 points games 2024-25", "lebron 30 point games 2024-25"),
    ],
)
def test_same_reading_as_the_symbol(asked, symbol):
    a, b = parse_query(asked), parse_query(symbol)
    assert a["route"] == b["route"]
    assert a["route_kwargs"] == b["route_kwargs"]


def test_most_counts_games_not_points_per_game():
    parsed = parse_query("most 30 or more point games 2024-25")
    assert parsed["route"] == "player_occurrence_leaders"
    assert parsed["route_kwargs"]["min_value"] == 30.0


def test_a_count_of_games_is_untouched():
    kwargs = parse_query("players with 3 or more 30 point games 2024-25")["route_kwargs"]
    assert kwargs["min_occurrences"] == 3
    assert kwargs["min_value"] == 30.0


@pytest.mark.parametrize(
    "query",
    [
        "top 5 points games",
        "top 10 points games last season",
        "top 3 points games vs lakers",
        "best 3 points games",
        "highest 5 points games",
        "lebron best 3 points games",
        "lebron top 3 points games",
        "lebron best 5 points games",
        "lebron last 5 points games",
    ],
)
def test_a_list_size_is_not_a_points_floor(query):
    # The number after "top", "best", "last" is how many games, not a floor
    # (#802 review): the plural wording keeps its earlier reading.
    from nbatools.commands.natural_query import _threshold_game_words

    assert "points games" in _threshold_game_words(query)
