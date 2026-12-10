"""C1: "30-plus" and "30 plus" read as the floor "30+".

"lebron 30-plus point games" listed every LeBron game with the bound dropped;
"most 30-plus point games" was refused; "who scored 30-plus 3 or more times"
dropped the count. Each now reads as the "30+" wording. "plus minus" and
"plus" joining two amounts ("30 plus 10 rebounds") are left alone.

Expected counts come from the raw fixture player game rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import _stat_spellings, parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


def _lebron_games() -> pd.DataFrame:
    games = pd.read_csv(_RAW / "2024-25_regular_season.csv")
    return games[games.player_name == "LeBron James"]


@pytest.mark.parametrize(
    ("asked", "rewritten"),
    [
        ("lebron 30-plus point games", "lebron 30+ point games"),
        ("lebron 30 plus points", "lebron 30+ points"),
        ("who scored 30-plus 3 or more times", "who scored 30+ 3 or more times"),
        ("who scored 30-plus in 3 games", "who scored 30+ in 3 games"),
        # Left alone.
        ("lebron plus minus", "lebron plus minus"),
        ("lebron 30 plus 10 rebounds", "lebron 30 plus 10 rebounds"),
        ("2 plus 2", "2 plus 2"),
    ],
)
def test_plus_spelling(asked, rewritten):
    assert _stat_spellings(asked) == rewritten


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    "query",
    ["lebron 30-plus point games 2024-25", "lebron 30 plus points 2024-25"],
)
def test_plus_keeps_the_floor(query):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok"
    rows = executed.to_dict()["sections"]["finder"]
    games = _lebron_games()
    assert sorted(r["game_id"] for r in rows) == sorted(games[games.pts >= 30].game_id)


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("plus", "symbol"),
    [
        ("most 30-plus point games 2024-25", "most 30+ point games 2024-25"),
        (
            "who scored 30-plus 3 or more times 2024-25",
            "who scored 30+ 3 or more times 2024-25",
        ),
        (
            "lebron 30 plus point games and 10 plus rebounds 2024-25",
            "lebron 30+ point games and 10+ rebounds 2024-25",
        ),
    ],
)
def test_same_reading_as_the_symbol(plus, symbol):
    a, b = parse_query(plus), parse_query(symbol)
    assert a["route"] == b["route"]
    assert a["route_kwargs"] == b["route_kwargs"]
