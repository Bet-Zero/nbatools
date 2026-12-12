"""C1: "who eliminated the celtics in 2023", "who knocked out the lakers last
season", "when were the celtics eliminated in 2023".

These listed the team's regular-season games. They now give the team's
playoff series that year, whose answer names the series it lost.

Expected values come from the raw fixture playoff rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


@pytest.mark.parametrize(
    "query,team,season",
    [
        ("who eliminated the celtics in 2024", "BOS", "2023-24"),
        ("who knocked out the lakers in the 2023 playoffs", "LAL", "2022-23"),
        ("which team eliminated the nuggets in 2024", "DEN", "2023-24"),
        ("when were the celtics eliminated in 2023", "BOS", "2022-23"),
    ],
)
def test_eliminated_reads_the_playoff_series(query, team, season):
    parsed = parse_query(query)
    assert parsed["route"] == "playoff_history"
    assert (parsed["route_kwargs"]["team"], parsed["route_kwargs"]["season"]) == (team, season)


def test_who_eliminated_names_the_series_lost():
    games = pd.read_csv(_RAW / "2025-26_playoffs.csv")
    nuggets = games[games.team_abbr == "DEN"].drop_duplicates("game_id").sort_values("game_date")
    last = nuggets.iloc[-1]
    assert last.wl == "L"
    executed = execute_natural_query("who eliminated the nuggets in 2026")
    assert executed.result_status == "ok", executed.result_reason
    series = executed.to_dict()["sections"]["series"]
    lost = [s for s in series if s["result"] == "Lost"]
    assert [s["opponent_team_abbr"] for s in lost] == [last.opponent_team_abbr]


# With no year, "who eliminated the nuggets" is their latest playoffs (the
# fixture's 2025-26), not every series they lost; "who knocked the nuggets
# out" and "what round were the nuggets eliminated" ask the same.
@pytest.mark.parametrize(
    "query",
    [
        "who eliminated the nuggets",
        "who knocked the nuggets out",
        "who knocked out the nuggets",
        "what round were the nuggets eliminated",
        "what round did the nuggets lose in",
        "who knocked the nuggets out of the playoffs",
    ],
)
def test_no_year_is_the_latest_playoffs(query):
    games = pd.read_csv(_RAW / "2025-26_playoffs.csv")
    nuggets = games[games.team_abbr == "DEN"].drop_duplicates("game_id").sort_values("game_date")
    last = nuggets.iloc[-1]
    parsed = parse_query(query)
    assert parsed["route"] == "playoff_history"
    assert (parsed["route_kwargs"]["team"], parsed["route_kwargs"]["season"]) == (
        "DEN",
        "2025-26",
    )
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    lost = [s for s in executed.to_dict()["sections"]["series"] if s["result"] == "Lost"]
    assert [s["opponent_team_abbr"] for s in lost] == [last.opponent_team_abbr]


def test_a_named_year_still_wins():
    parsed = parse_query("what round were the nuggets eliminated in 2024")
    assert parsed["route_kwargs"]["season"] == "2023-24"
