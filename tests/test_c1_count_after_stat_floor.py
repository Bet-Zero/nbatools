"""C1: a count of games after a stated stat floor is not the floor.

"lebron 30 points 3+ times" and "lebron 30 points 3 or more times" read
"3+" as a 3-point floor and listed every game; "lebron 30 points in 3+ games"
did the same before refusing. The stated "30 points" now stays the floor.
A bare "30+" with no other stat floor keeps its reading.

Expected games come from the raw fixture player game rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands._parse_helpers import extract_min_value
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


def _lebron_games() -> pd.DataFrame:
    games = pd.read_csv(_RAW / "2024-25_regular_season.csv")
    return games[games.player_name == "LeBron James"]


@pytest.mark.parametrize(
    ("text", "stat", "value"),
    [
        ("lebron 30 points 3+ times", "pts", 30.0),
        ("lebron 30 points 3 or more times", "pts", 30.0),
        ("lebron 30 points in 3+ games", "pts", 30.0),
        ("lebron 10 rebounds 3 or more different games", "reb", 10.0),
        # No stated floor before the count: unchanged.
        ("lebron 30+ points", "pts", 30.0),
        ("lebron 30 or more points", "pts", 30.0),
        ("lebron 30+ games", None, 30.0),
    ],
)
def test_min_value(text, stat, value):
    assert extract_min_value(text, stat) == value


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("query", "stat", "floor"),
    [
        ("lebron 30 points 3+ times 2024-25", "pts", 30),
        ("lebron 30 points 3 or more times 2024-25", "pts", 30),
        ("lebron 10 rebounds 3+ times 2024-25", "reb", 10),
    ],
)
def test_keeps_the_stated_floor(query, stat, floor):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok"
    rows = executed.to_dict()["sections"]["finder"]
    games = _lebron_games()
    assert sorted(r["game_id"] for r in rows) == sorted(games[games[stat] >= floor].game_id)
