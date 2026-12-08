""" "<player> stats vs <team>" reads as his averages against that team."""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _fixture_games(player: str, opponent: str, season: str) -> list[float]:
    frame = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
    rows = frame[(frame["player_name"] == player) & (frame["opponent_team_abbr"] == opponent)]
    return [float(points) for points in rows["pts"]]


@pytest.mark.parametrize(
    "query",
    [
        "luka doncic stats vs the celtics",
        "Luka Doncic stats against Boston",
        "luka doncic stats versus the celtics",
        "luka doncic stats vs. the celtics",
    ],
)
def test_stats_against_a_team_are_his_averages_against_them(query):
    points = _fixture_games("Luka Dončić", "BOS", "2025-26")
    assert points  # the fixture has Luka games against Boston this season
    result = execute_natural_query(query)
    assert result.route == "player_game_summary", result.metadata
    assert result.metadata["opponent"] == "BOS"
    (summary,) = result.result.to_dict()["sections"]["summary"]
    assert summary["games"] == len(points)
    assert summary["pts_avg"] == pytest.approx(sum(points) / len(points), abs=0.051)


def test_a_named_season_is_kept():
    points = _fixture_games("Luka Dončić", "BOS", "2024-25")
    result = execute_natural_query("luka doncic stats vs the celtics in 2024-25")
    assert result.metadata["season"] == "2024-25"
    (summary,) = result.result.to_dict()["sections"]["summary"]
    assert summary["games"] == len(points)


def test_no_game_this_season_searches_every_season():
    # LeBron never plays Phoenix in the fixture, so the search widens to every
    # season (owner rule "this season, else all") and still finds none.
    result = execute_natural_query("lebron james stats vs the suns")
    assert result.result_status != "ok"
    assert result.result.reason == "no_match"
    assert result.metadata["start_season"] == "1996-97"
    assert any("every season since 1996-97" in note for note in result.metadata["notes"])


@pytest.mark.parametrize(
    "query,route",
    [
        # Lists, counts and bars stay game lists.
        ("luka doncic games vs the celtics", "player_game_finder"),
        ("luka doncic 30 point games vs the celtics", "player_game_finder"),
        # An ordered list, or one game, keeps the newest-first list.
        ("luka doncic stats vs the celtics sorted by points", "player_game_finder"),
        ("luka doncic stats vs the celtics ranked by points", "player_game_finder"),
        ("luka doncic stats vs the celtics top 3", "player_game_finder"),
        ("luka doncic stats vs the celtics last meeting", "player_game_finder"),
        ("luka doncic stats vs the celtics most recent game", "player_game_finder"),
        # A second player after "vs" is not a team opponent.
        ("lebron stats vs curry", "player_game_finder"),
    ],
)
def test_other_wordings_keep_their_route(query, route):
    assert parse_query(query)["route"] == route
