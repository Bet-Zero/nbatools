""" "show 10 ... games" on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_show_10_lebron_30_point_games_in_2017_18():
    # Public record: LeBron scored 30+ in well over 10 games in 2017-18, so 10
    # are listed, each with 30 or more.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("show 10 lebron games with 30 points in 2017-18")
    assert result.route == "player_game_finder", result.metadata
    games = result.result.to_dict()["sections"]["finder"]
    assert len(games) == 10
    assert all(game["pts"] >= 30 and game["season"] == "2017-18" for game in games)
