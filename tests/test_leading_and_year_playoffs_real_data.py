""" "who scored the most points in the 2023 playoffs" on the pinned real data
(2026-12-11): the 2022-23 playoff points board, each row checked against the
raw player_game_stats rows."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_2023_playoffs_points_board_matches_the_box_scores():
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query("who scored the most points in the 2023 playoffs")
    assert executed.result_status == "ok", executed.result_reason
    payload = executed.result.to_dict()
    assert payload["metadata"]["season"] == "2022-23"
    assert payload["metadata"]["season_type"] == "Playoffs"
    rows = payload["sections"]["leaderboard"]
    assert rows

    raw = data_read_csv("raw/player_game_stats/2022-23_playoffs.csv")
    by_player = raw.groupby("player_id")["pts"].agg(["mean", "size"])
    for row in rows:
        mean, games = by_player.loc[int(row["player_id"])]
        assert int(row["games_played"]) == int(games), row["player_name"]
        assert row["pts_per_game"] == pytest.approx(mean), row["player_name"]
    values = [row["pts_per_game"] for row in rows]
    assert values == sorted(values, reverse=True)
