""" "Biggest wins" with no team on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_biggest_win_of_2021_22_is_memphis_by_73():
    # Public record: Memphis beat Oklahoma City 152-79 on 2021-12-02, the
    # largest margin in NBA history.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("biggest win in 2021-22")
    assert result.result_status == "ok", result.metadata
    (game,) = result.result.to_dict()["sections"]["finder"]
    assert game["team_abbr"] == "MEM"
    assert game["opponent_team_abbr"] == "OKC"
    assert int(game["plus_minus"]) == 73
    assert str(game["game_date"])[:10] == "2021-12-02"


def test_biggest_wins_list_each_game_once():
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("10 biggest wins in 2021-22")
    games = result.result.to_dict()["sections"]["finder"]
    assert len(games) == 10
    assert all(g["wl"] == "W" for g in games)
    margins = [int(g["plus_minus"]) for g in games]
    assert margins == sorted(margins, reverse=True) and margins[0] == 73
    assert len({str(g["game_id"]) for g in games}) == 10
