""" "most points in a season ever" and "best record in nba history" on the
real data, worked out from the raw game rows over every served season: the
top player season total, and the best single team-season win rate."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _seasons() -> list[str]:
    from nbatools.commands._seasons import resolve_career

    start, end = resolve_career("Regular Season")
    return [f"{y}-{str(y + 1)[-2:]}" for y in range(int(start[:4]), int(end[:4]) + 1)]


def _board(query: str) -> list[dict]:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.result.to_dict()["sections"]["leaderboard"]


def test_most_points_in_a_season_ever_is_a_season_total():
    best = None
    for season in _seasons():
        raw = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
        totals = raw.groupby("player_id").agg(name=("player_name", "last"), pts=("pts", "sum"))
        top = totals.loc[totals.pts.idxmax()]
        if best is None or top.pts > best[2]:
            best = (top["name"], season, int(top.pts))
    top = _board("most points in a season ever")[0]
    assert (top["player_name"], top["season"], int(top["pts_total"])) == best


def test_best_record_in_nba_history_is_one_season():
    best = None
    for season in _seasons():
        raw = data_read_csv(f"raw/team_game_stats/{season}_regular_season.csv")
        pct = raw.assign(win=raw.wl.eq("W")).groupby("team_abbr")["win"].mean()
        if best is None or pct.max() > best[1]:
            best = (season, pct.max())
    top = _board("best record in nba history")[0]
    assert top["season"] == best[0]
    assert top["win_pct"] == pytest.approx(best[1], abs=0.001)
