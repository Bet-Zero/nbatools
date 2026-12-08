""" "show 10 LeBron games with 20 points" lists 10 games (2026-12-08).

The number was dropped, so the list had the default length. A number right
before a stat ("show 30 point games") is still a bar, and "the last 10" is
still a window.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _lebron(season: str = "2025-26"):
    frame = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
    return frame[frame["player_name"] == "LeBron James"]


@pytest.mark.parametrize(
    "query,n,route",
    [
        ("show 10 LeBron James games with 20 points 2025-26", 10, "player_game_finder"),
        ("show 40 lebron games with 20 points", 40, "player_game_finder"),
        ("give me 7 games where lebron scored 20", 7, "player_game_finder"),
        ("show me 5 lakers wins", 5, "game_finder"),
        ("show me 3 lakers losses in 2025-26", 3, "game_finder"),
        ("list 3 jokic triple doubles", 3, "player_game_finder"),
        ("show 10 lebron games", 10, "player_game_finder"),
    ],
)
def test_the_number_of_games_is_kept(query, n, route):
    result = execute_natural_query(query)
    assert result.route == route, result.metadata
    assert len(result.result.to_dict()["sections"]["finder"]) == n


def test_kept_games_still_meet_the_bar():
    assert (_lebron()["pts"] >= 20).sum() >= 10
    result = execute_natural_query("show 10 LeBron James games with 20 points 2025-26")
    assert all(game["pts"] >= 20 for game in result.result.to_dict()["sections"]["finder"])


def test_show_n_games_are_the_most_recent():
    expected = sorted(_lebron()["game_date"].astype(str), reverse=True)[:10]
    result = execute_natural_query("show 10 lebron games")
    shown = [str(game["game_date"])[:10] for game in result.result.to_dict()["sections"]["finder"]]
    assert shown == [date[:10] for date in expected]


@pytest.mark.parametrize(
    "query,limit_ok",
    [
        # A bar, not a count.
        ("show 30 point games lebron", lambda limit: limit != 30),
        ("show 20 rebound games", lambda limit: limit != 20),
        # A window, not a count.
        ("show me the last 10 lebron games", lambda limit: True),
    ],
)
def test_a_bar_or_window_is_not_a_count(query, limit_ok):
    parsed = parse_query(query)
    assert parsed.get("game_top_n") is None
    assert limit_ok(parsed["route_kwargs"].get("limit"))
