"""C1: league-wide season rankings and "in nba history".

- "highest scoring season ever", "best rebounding season of all time": each
  player season ranked on its own, as "most points in a season" does. These
  ranked career averages (Luka's 1996-97-to-now average first).
- "most points in nba history", "most 3s in a season in league history", "in
  the history of the nba": all time, as "ever" reads. These were refused.
  A team's history ("lakers playoff history") is unchanged.

Expected values come from the raw fixture rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")
_SEASONS = ("2023-24", "2024-25", "2025-26")


def _rows() -> pd.DataFrame:
    return pd.concat([pd.read_csv(_RAW / f"{season}_regular_season.csv") for season in _SEASONS])


def _board(query: str) -> list[dict]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    assert executed.route == "season_leaders"
    return executed.to_dict()["sections"]["leaderboard"]


@pytest.mark.parametrize(
    ("query", "stat"),
    [
        ("highest scoring season ever", "pts"),
        ("best scoring season of all time", "pts"),
        ("highest scoring seasons in nba history", "pts"),
        ("best rebounding season ever", "reb"),
        ("top 5 scoring seasons ever", "pts"),
        ("top 10 scoring seasons of all time", "pts"),
        # "greatest" and "passing" read as "best" and "assist".
        ("greatest scoring season", "pts"),
        ("greatest scoring season ever", "pts"),
        ("best passing season ever", "ast"),
        ("top 5 passing seasons", "ast"),
        ("greatest rebounding seasons of all time", "reb"),
    ],
)
def test_best_stat_season_ranks_player_seasons(query: str, stat: str) -> None:
    raw = _rows()
    averages = raw.groupby(["player_name", "season"])[stat].mean()

    board = _board(query)
    assert board
    keys = [(row["player_name"], row["season"]) for row in board]
    assert len(set(keys)) == len(keys)
    values = [row[f"{stat}_per_game"] for row in board]
    assert values == sorted(values, reverse=True)
    for key, value in zip(keys, values):
        assert value == pytest.approx(averages[key], abs=0.01)
    # Seasons, not careers: the top season is the best player season served.
    assert keys[0] == averages.idxmax()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("most points in nba history", "most points ever"),
        ("most points in a game in nba history", "most points in a game ever"),
        ("most 3s in a season in league history", "most 3s in a season ever"),
        ("who has the most assists in the history of the nba", "who has the most assists ever"),
        ("most rebounds in a game in history", "most rebounds in a game ever"),
    ],
)
def test_in_nba_history_reads_as_ever(query: str, expected: str) -> None:
    parsed, same = parse_query(query), parse_query(expected)
    assert not parsed["route_kwargs"].get("unsupported_filters")
    assert parsed["route"] == same["route"]
    for key in ("stat", "season", "start_season", "end_season", "per_season"):
        assert parsed["route_kwargs"].get(key) == same["route_kwargs"].get(key), key


def test_most_points_in_nba_history_is_the_career_total() -> None:
    raw = _rows()
    totals = raw.groupby("player_name")["pts"].sum().sort_values(ascending=False)

    executed = execute_natural_query("most points in nba history")
    assert executed.result_status == "ok", executed.result_reason
    top = executed.to_dict()["sections"]["leaderboard"][0]
    assert top["player_name"] == totals.index[0]
    assert int(top["pts_total"]) == int(totals.iloc[0])


def test_team_history_unchanged() -> None:
    assert parse_query("lakers playoff history")["route"] == "playoff_history"
