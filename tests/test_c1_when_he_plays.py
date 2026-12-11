"""C1: "lebron stats when he plays the celtics", "... when playing boston": his
games against that team, summarised as "lebron stats against the celtics"
is. These listed the games. "when playing at home", "when he plays well"
and "when lebron plays" (a teammate) are unchanged.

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


@pytest.mark.parametrize(
    "query",
    [
        "lebron stats when he plays the celtics in 2024-25",
        "lebron stats when playing the celtics in 2024-25",
        "lebron averages when he plays against boston in 2024-25",
        "lebron stats whenever he faces the celtics in 2024-25",
    ],
)
def test_when_he_plays_a_team_is_his_summary_against_it(query: str) -> None:
    rows = pd.read_csv(_RAW / "2024-25_regular_season.csv")
    games = rows[(rows["player_name"] == "LeBron James") & (rows["opponent_team_abbr"] == "BOS")]
    assert len(games)

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    assert executed.route == "player_game_summary"
    summary = executed.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(games)
    assert summary["pts_avg"] == pytest.approx(games["pts"].mean(), abs=0.05)


@pytest.mark.parametrize(
    ("query", "key", "value"),
    [
        ("lakers record when playing at home", "home_only", True),
        ("lakers record when lebron plays", "with_player", "LeBron James"),
        ("lakers record when they play the celtics", "opponent", "BOS"),
    ],
)
def test_other_when_clauses_unchanged(query: str, key: str, value) -> None:
    assert parse_query(query)["route_kwargs"][key] == value


def test_alongside_a_teammate_is_not_an_opponent() -> None:
    kwargs = parse_query("lebron stats when he plays alongside ad")["route_kwargs"]
    assert kwargs.get("opponent") is None
