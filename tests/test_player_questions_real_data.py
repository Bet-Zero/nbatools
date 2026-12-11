""" "is lebron averaging 25 points in 2024-25" and "lebron and luka last 5
games 2024-25" on the pinned real data, worked out from the raw player game
rows."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _raw():
    return data_read_csv("raw/player_game_stats/2024-25_regular_season.csv")


def _execute(query: str):
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", (executed.result_reason, executed.metadata)
    return executed


def test_is_lebron_averaging_25_is_his_season_summary():
    games = _raw()
    games = games[games.player_name == "LeBron James"]
    executed = _execute("is lebron averaging 25 points in 2024-25")
    assert executed.route == "player_game_summary"
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(games)
    assert summary["pts_avg"] == pytest.approx(games.pts.mean(), abs=0.05)


def test_lebron_and_luka_last_5_games():
    raw = _raw()
    executed = _execute("lebron and luka last 5 games in 2024-25")
    assert executed.route == "player_compare"
    rows = {r["player_name"]: r for r in executed.result.to_dict()["sections"]["summary"]}
    for name in ("LeBron James", "Luka Dončić"):
        games = raw[raw.player_name == name].sort_values(["game_date", "game_id"]).tail(5)
        assert rows[name]["games"] == 5
        assert rows[name]["pts_avg"] == pytest.approx(games.pts.mean(), abs=0.05)
