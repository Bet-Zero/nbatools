""" "Last time ..." questions on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_last_meeting_of_two_teams_in_a_season():
    # Public record: Golden State and Cleveland met twice in the 2017-18
    # regular season, on 2017-12-25 and 2018-01-15; the last was in Cleveland.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("last time the cavs played the warriors in 2017-18")
    assert result.result_status == "ok", result.metadata
    (game,) = result.result.to_dict()["sections"]["finder"]
    assert game["team_abbr"] == "CLE" and game["opponent_team_abbr"] == "GSW"
    assert str(game["game_date"])[:10] == "2018-01-15"


def test_last_time_without_the_is_one_game():
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("last time lebron scored 40 in 2017-18")
    assert result.result_status == "ok", result.metadata
    games = result.result.to_dict()["sections"]["finder"]
    assert len(games) == 1
    assert games[0]["pts"] >= 40

    from nbatools.data_source import data_read_csv

    season = data_read_csv("raw/player_game_stats/2017-18_regular_season.csv")
    forties = season[(season["player_name"] == "LeBron James") & (season["pts"] >= 40)]
    assert str(games[0]["game_date"])[:10] == max(str(d)[:10] for d in forties["game_date"])
