""" "lebron stats when he plays the celtics in 2024-25" on the pinned real
data, worked out from the raw player game rows."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_lebron_stats_when_he_plays_the_celtics():
    from nbatools.query_service import execute_natural_query

    raw = data_read_csv("raw/player_game_stats/2024-25_regular_season.csv")
    games = raw[(raw.player_name == "LeBron James") & (raw.opponent_team_abbr == "BOS")]
    executed = execute_natural_query("lebron stats when he plays the celtics in 2024-25")
    assert executed.result_status == "ok", executed.result_reason
    assert executed.route == "player_game_summary"
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(games)
    assert summary["pts_avg"] == pytest.approx(games.pts.mean(), abs=0.05)
