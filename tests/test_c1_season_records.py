"""C1: the single-season records fans ask for.

- "most points in a season ever", "most 3s in a season ever": the season
  total (Kobe's 2,832 in 2005-06), not the best scoring average. "per game"
  and "highest scoring season" keep the average.
- "highest scoring team season ever": each team season on its own (it ranked
  whole spans).
- "best record in nba history", "best record ever": one season's record (it
  ranked each franchise over every season served).

Expected values come from the raw fixture rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw")
_SEASONS = ("2023-24", "2024-25", "2025-26")


def _rows(kind: str) -> pd.DataFrame:
    return pd.concat(
        pd.read_csv(_RAW / kind / f"{season}_regular_season.csv").assign(season=season)
        for season in _SEASONS
    )


def _board(query: str) -> list[dict]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.to_dict()["sections"]["leaderboard"]


@pytest.mark.parametrize(
    ("query", "stat"),
    [
        ("most points in a season ever", "pts"),
        ("most 3s in a season ever", "fg3m"),
        ("who has the most rebounds in a single season", "reb"),
    ],
)
def test_most_in_a_season_is_the_season_total(query, stat):
    totals = _rows("player_game_stats").groupby(["player_name", "season"])[stat].sum()
    rows = _board(query)
    top = totals.max()
    assert rows[0][f"{stat}_total"] == top
    assert (rows[0]["player_name"], rows[0]["season"]) in set(totals[totals == top].index)
    seasons = [(r["player_name"], r["season"]) for r in rows]
    assert len(seasons) == len(set(seasons))


def test_highest_scoring_team_season():
    games = _rows("team_game_stats")
    ppg = games.groupby(["team_abbr", "season"])["pts"].mean()
    rows = _board("highest scoring team season ever")
    assert rows[0]["pts_per_game"] == pytest.approx(ppg.max())
    assert (rows[0]["team_abbr"], rows[0]["season"]) == ppg.idxmax()


@pytest.mark.parametrize(
    ("query", "best"),
    [
        ("best record in nba history", True),
        ("best record ever", True),
        ("worst record of all time", False),
    ],
)
def test_record_ever_is_one_season(query, best):
    games = _rows("team_game_stats")
    pct = games.assign(win=games["wl"].eq("W")).groupby(["team_abbr", "season"])["win"].mean()
    target = pct.max() if best else pct.min()
    rows = _board(query)
    assert rows[0]["win_pct"] == pytest.approx(target, abs=0.001)
    assert (rows[0]["team_abbr"], rows[0]["season"]) in set(pct[pct == target].index)
