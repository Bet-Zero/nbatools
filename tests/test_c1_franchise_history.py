"""C1: a team's all-time leaders.

- "most points in lakers history", "most 3s in warriors history": the team's
  players over every season served, ranked by total (it answered this
  season's team games).
- "lakers all time leading scorer", "most points by a laker ever": the
  total, not the best scoring average.
- "most points in a game in lakers history": the best single games by Lakers
  players.

Expected values come from the raw fixture rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw")
_SEASONS = ("2023-24", "2024-25", "2025-26")


def _rows() -> pd.DataFrame:
    return pd.concat(
        pd.read_csv(_RAW / "player_game_stats" / f"{season}_regular_season.csv")
        for season in _SEASONS
    )


def _sections(query: str) -> dict:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.to_dict()["sections"]


@pytest.mark.parametrize(
    ("query", "team", "stat"),
    [
        ("most points in lakers history", "LAL", "pts"),
        ("who has the most points in lakers history", "LAL", "pts"),
        ("most 3s in warriors history", "GSW", "fg3m"),
        ("most assists in celtics franchise history", "BOS", "ast"),
        ("lakers all time leading scorer", "LAL", "pts"),
        ("most points by a laker ever", "LAL", "pts"),
    ],
)
def test_team_all_time_total(query, team, stat):
    rows = _rows()
    totals = rows[rows.team_abbr == team].groupby("player_name")[stat].sum()
    board = _sections(query)["leaderboard"]
    top = totals.max()
    assert board[0][f"{stat}_total"] == top
    assert board[0]["player_name"] in set(totals[totals == top].index)
    assert all(r["team_abbr"] == team for r in board)


def test_most_points_in_a_game_in_team_history():
    rows = _rows()
    lakers = rows[rows.team_abbr == "LAL"]
    finder = _sections("most points in a game in lakers history")["finder"]
    assert finder[0]["pts"] == lakers.pts.max()


@pytest.mark.parametrize(
    "query",
    [
        # A team's own record stays the team's.
        "most wins in lakers history",
        "lakers best season in franchise history",
    ],
)
def test_team_own_history_is_not_a_player_board(query):
    assert parse_query(query)["route"] != "season_leaders"


@pytest.mark.parametrize(
    ("query", "stat"),
    [
        ("lakers leading scorer this season", "pts"),
        ("lakers leading scorer since 2010 per game", "pts"),
    ],
)
def test_rates_stay_rates(query, stat):
    assert parse_query(query)["route_kwargs"]["stat"] == stat
