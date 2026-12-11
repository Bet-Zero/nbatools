"""C1: "plus" between two stat amounts is "and".

"lebron 20 points plus 10 rebounds" kept only the rebounds and "lebron 20
plus points plus 10 rebounds" only the points. Both now keep both floors, as
"20 points and 10 rebounds" does. "plus minus" and "30 points plus 5" (no
second stat) are left alone.

Expected games come from the raw fixture player game rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import _stat_spellings
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


def _games(player: str) -> pd.DataFrame:
    games = pd.read_csv(_RAW / "2024-25_regular_season.csv")
    return games[games.player_name == player]


@pytest.mark.parametrize(
    ("asked", "rewritten"),
    [
        ("lebron 20 points plus 10 rebounds", "lebron 20 points and 10 rebounds"),
        ("lebron 20 plus points plus 10 rebounds", "lebron 20+ points and 10 rebounds"),
        (
            "jokic 20 points plus 10 rebounds plus 10 assists",
            "jokic 20 points and 10 rebounds and 10 assists",
        ),
        # Left alone.
        ("lebron 20 points plus minus", "lebron 20 points plus minus"),
        ("lebron 30 points plus 5", "lebron 30 points plus 5"),
    ],
)
def test_plus_between_amounts(asked, rewritten):
    assert _stat_spellings(asked) == rewritten


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("query", "player", "mask"),
    [
        (
            "lebron 20 points plus 10 rebounds 2024-25",
            "LeBron James",
            lambda g: (g.pts >= 20) & (g.reb >= 10),
        ),
        (
            "lebron 20 plus points plus 10 rebounds 2024-25",
            "LeBron James",
            lambda g: (g.pts >= 20) & (g.reb >= 10),
        ),
        (
            "jokic 20 points plus 10 rebounds plus 10 assists 2024-25",
            "Nikola Jokić",
            lambda g: (g.pts >= 20) & (g.reb >= 10) & (g.ast >= 10),
        ),
    ],
)
def test_keeps_every_floor(query, player, mask):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok"
    rows = executed.to_dict()["sections"]["finder"]
    games = _games(player)
    assert sorted(r["game_id"] for r in rows) == sorted(games[mask(games)].game_id)
