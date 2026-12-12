""" "most points in lakers history" and "lakers all time leading scorer" on the
real data: the Lakers' players over every served season, ranked by total
points, worked out from the raw player game rows."""

from __future__ import annotations

import pandas as pd
import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _lakers_totals() -> pd.Series:
    from nbatools.commands._seasons import resolve_career

    start, end = resolve_career("Regular Season")
    frames = []
    for year in range(int(start[:4]), int(end[:4]) + 1):
        season = f"{year}-{str(year + 1)[-2:]}"
        raw = data_read_csv(
            f"raw/player_game_stats/{season}_regular_season.csv",
            usecols=["player_id", "player_name", "team_abbr", "pts"],
        )
        frames.append(raw[raw.team_abbr == "LAL"])
    rows = pd.concat(frames)
    return rows.groupby("player_id").agg(name=("player_name", "last"), pts=("pts", "sum")).pts


@pytest.mark.parametrize(
    "query", ["most points in lakers history", "lakers all time leading scorer"]
)
def test_lakers_all_time_points(query):
    from nbatools.query_service import execute_natural_query

    totals = _lakers_totals().sort_values(ascending=False)
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    board = executed.result.to_dict()["sections"]["leaderboard"]
    assert int(board[0]["player_id"]) == int(totals.index[0])
    assert int(board[0]["pts_total"]) == int(totals.iloc[0])
