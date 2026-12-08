""" "jokic triple doubles" on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]

_STATS = ("pts", "reb", "ast", "stl", "blk")


def test_bare_triple_doubles_is_his_game_list():
    from nbatools.data_source import data_read_csv
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("jokic triple doubles")
    assert result.route == "player_game_finder", result.metadata
    assert result.result_status == "ok", result.metadata
    season = result.metadata.get("season") or result.metadata.get("end_season")
    print("season", season, result.metadata.get("start_season"))
    games = result.result.to_dict()["sections"]["finder"]
    assert games
    assert all(sum(game[stat] >= 10 for stat in _STATS) >= 3 for game in games)
    if result.metadata.get("start_season") is None:
        frame = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
        rows = frame[frame["player_name"] == "Nikola Jokić"]
        expected = int(((rows[list(_STATS)] >= 10).sum(axis=1) >= 3).sum())
        cut = result.result.metadata.get("row_limit_cut") or {}
        shown = cut.get("matching_games", len(games))
        assert shown == expected


def test_count_in_2024_25_matches_the_public_record():
    # Public record: Jokic had 34 regular-season triple-doubles in 2024-25.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("how many triple doubles did jokic have in 2024-25")
    assert result.result_status == "ok", result.metadata
    assert result.result.to_dict()["sections"]["count"] == [{"count": 34}]
