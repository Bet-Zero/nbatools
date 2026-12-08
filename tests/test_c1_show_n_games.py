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
    "query,bar",
    [
        # A number before a stat is a bar, not a count.
        ("show 30 point games lebron", 30.0),
        ("show 20 rebound games", 20.0),
    ],
)
def test_a_bar_is_not_a_count(query, bar):
    parsed = parse_query(query)
    assert parsed.get("game_top_n") is None
    assert parsed["route_kwargs"]["min_value"] == bar


def test_a_window_is_not_a_count():
    parsed = parse_query("show me the last 10 lebron games")
    assert parsed.get("game_top_n") is None
    assert parsed["route_kwargs"]["last_n"] == 10


@pytest.mark.parametrize(
    "query,route",
    [
        # A summary word keeps the summary (the N itself is a known gap).
        ("show 10 lebron games average", "player_game_summary"),
        ("show 5 lebron games summary", "player_game_summary"),
        ("show 5 lakers wins record", "team_record"),
        ("show 3 lakers wins average margin", "game_summary"),
        ("show 10 lebron games totals", "player_game_summary"),
        ("show 10 lebron games stats", "player_game_summary"),
        ("show 10 lebron games splits", "player_game_summary"),
        ("show 10 lebron games shooting percentage", "player_game_summary"),
        # Streak lengths and board sizes are not a list size.
        ("show 3 game losing streaks", "team_streak_finder"),
        ("show 10 teams with the most wins", "team_record_leaderboard"),
    ],
)
def test_other_answers_keep_their_route(query, route):
    parsed = parse_query(query)
    assert parsed["route"] == route
    assert parsed.get("game_top_n") is None


@pytest.mark.parametrize("query", ["show 5 three games", "show 5 3 pointer games"])
def test_a_number_of_threes_is_a_bar_and_the_cut_is_noted(query):
    frame = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    matched = int((frame["fg3m"] >= 5).sum())
    assert matched > 25
    result = execute_natural_query(query)
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert f"25 most recent of {matched} matching games shown" in result.result.caveats


@pytest.mark.parametrize(
    "query,n,descending",
    [
        ("show the 5 best lebron games", 5, True),
        ("show 5 best lebron games", 5, True),
        ("show 3 worst lebron games", 3, False),
    ],
)
def test_best_and_worst_still_rank_by_points(query, n, descending):
    points = sorted(_lebron()["pts"], reverse=descending)[:n]
    result = execute_natural_query(query)
    assert [game["pts"] for game in result.result.to_dict()["sections"]["finder"]] == points
