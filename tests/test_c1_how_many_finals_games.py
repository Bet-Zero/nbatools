""" "how many Finals games ..." counts games in the Finals (2026-12-08).

"how many Finals" was blocked as a round filter so that "how many Finals has
LeBron won" would not count games; that also caught "how many Finals games",
which then ran with no season at all and failed.
"""

import pytest

from nbatools.commands.natural_query import parse_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query,route",
    [
        ("how many finals games have the warriors beaten the cavs", "game_finder"),
        ("how many finals games have the lakers won", "game_finder"),
        ("how many finals games has lebron played", "player_game_finder"),
        ("how many finals games did lebron score 30", "player_game_finder"),
    ],
)
def test_finals_games_are_filtered_to_the_finals(query, route):
    parsed = parse_query(query)
    assert parsed["route"] == route
    kwargs = parsed["route_kwargs"]
    assert kwargs["series_situation"] == "round_04"
    assert kwargs["start_season"] == "1996-97"
    assert not kwargs.get("unsupported_filters")


@pytest.mark.parametrize(
    "query", ["how many finals has lebron won", "how many finals has lebron been to"]
)
def test_how_many_finals_is_not_a_game_filter(query):
    assert parse_query(query)["route_kwargs"].get("series_situation") is None


def test_finals_games_in_a_row_is_not_a_plain_count():
    # A streak; until streak counts are answered, the round must not turn it
    # into a plain win total.
    kwargs = parse_query("how many finals games in a row have the warriors won")["route_kwargs"]
    assert kwargs.get("series_situation") is None
