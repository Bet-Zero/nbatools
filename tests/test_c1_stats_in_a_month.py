""" "LeBron stats in March" is his stats over March, like "stats this season",
not a list of his March games. It (and "stats this month", "stats from
January to March") listed the games. A single day and a game condition
still list games."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.query, pytest.mark.fixture_data]

RAW = Path("qa/fixtures/query_engine_sample/data/raw")


@pytest.mark.parametrize(
    "query,route",
    [
        ("lebron stats in march 2026", "player_game_summary"),
        ("lebron stats this month", "player_game_summary"),
        ("lebron stats from january to march 2026", "player_game_summary"),
        ("lebron numbers in the month of march 2026", "player_game_summary"),
        ("lakers stats in march 2026", "game_summary"),
        # One day, or a game condition: the games.
        ("lebron stats on march 5 2026", "player_game_finder"),
        ("lebron 30 point games in march 2026", "player_game_finder"),
    ],
)
def test_stats_over_a_month_are_a_summary(query, route):
    assert parse_query(query)["route"] == route


def test_lebron_stats_in_march_from_the_rows():
    rows = pd.read_csv(RAW / "player_game_stats" / "2025-26_regular_season.csv")
    dates = pd.to_datetime(rows["game_date"]).dt.date.astype(str)
    march = rows[
        (rows["player_name"] == "LeBron James") & (dates >= "2026-03-01") & (dates <= "2026-03-31")
    ]
    assert len(march)
    executed = execute_natural_query("lebron stats in march 2026")
    summary = executed.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(march)
    assert summary["pts_avg"] == pytest.approx(march["pts"].mean(), abs=0.05)
