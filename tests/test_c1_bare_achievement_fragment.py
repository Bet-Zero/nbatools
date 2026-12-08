""" "<player> triple doubles" with nothing else lists his triple doubles.

It used to refuse as ambiguous; "<player> double doubles" was already a game
list, and the owner rule for a game list with no season is "this season, else
all".
"""

import pytest

from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _fixture_triple_doubles(player: str, season: str) -> int:
    frame = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
    rows = frame[frame["player_name"] == player]
    tens = (rows[["pts", "reb", "ast", "stl", "blk"]] >= 10).sum(axis=1)
    return int((tens >= 3).sum())


@pytest.mark.parametrize("query", ["jokic triple doubles", "Jokic triple doubles"])
def test_bare_triple_doubles_lists_his_games_this_season(query):
    expected = _fixture_triple_doubles("Nikola Jokić", "2025-26")
    assert expected  # the fixture has Jokic triple doubles this season
    result = execute_natural_query(query)
    assert result.route == "player_game_finder", result.metadata
    assert result.result_status == "ok"
    assert result.metadata["season"] == "2025-26"
    games = result.result.to_dict()["sections"]["finder"]
    assert expected <= 25  # the whole list is shown, so every game is checked
    assert len(games) == expected
    assert all(
        sum(game[stat] >= 10 for stat in ("pts", "reb", "ast", "stl", "blk")) >= 3 for game in games
    )


def test_a_count_wording_still_counts():
    expected = _fixture_triple_doubles("Nikola Jokić", "2025-26")
    result = execute_natural_query("how many triple doubles does jokic have")
    assert result.result_status == "ok"
    assert result.metadata["season"] == "2025-26"
    assert result.result.to_dict()["sections"]["count"] == [{"count": expected}]


@pytest.mark.parametrize(
    "query", ["celtics recently", "tatum vs knicks", "best games booker", "thunder clutch"]
)
def test_other_bare_fragments_still_ask_for_more(query):
    result = execute_natural_query(query)
    assert result.result_status != "ok"
    assert result.result.reason == "ambiguous"
