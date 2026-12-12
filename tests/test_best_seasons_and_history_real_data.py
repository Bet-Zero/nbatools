""" "highest scoring season ever" and "most points in a game in nba history" on
the pinned real data, worked out from the raw player game rows: the top
player season by points per game (James Harden's 2018-19), and the top
single-game score across every served season."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _board(query: str) -> list[dict]:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.result.to_dict()["sections"]["leaderboard"]


@pytest.mark.parametrize("query", ["highest scoring season ever", "greatest scoring season ever"])
def test_highest_scoring_season_ever_is_a_player_season(query):
    raw = data_read_csv("raw/player_game_stats/2018-19_regular_season.csv")
    harden = raw[raw.player_name == "James Harden"]
    board = _board(query)
    top = board[0]
    assert (top["player_name"], top["season"]) == ("James Harden", "2018-19")
    assert top["pts_per_game"] == pytest.approx(harden.pts.mean(), abs=0.01)
    assert len({(row["player_name"], row["season"]) for row in board}) == len(board)


def test_most_points_in_a_game_in_nba_history():
    from nbatools.commands._seasons import resolve_career

    start, end = resolve_career("Regular Season")
    best = None
    for year in range(int(start[:4]), int(end[:4]) + 1):
        season = f"{year}-{str(year + 1)[-2:]}"
        raw = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
        top = raw.loc[raw.pts.idxmax()]
        if best is None or top.pts > best.pts:
            best = top
    top = _board("most points in a game in nba history")[0]
    assert (top["player_name"], int(top["pts"])) == (best.player_name, int(best.pts))
