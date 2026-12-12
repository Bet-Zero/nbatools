"""C1: two teams named side by side.

"closest lakers celtics games", "lakers celtics games", "lakers celtics
record" and "closest games between the lakers and celtics" kept only the
Celtics and listed their games against everyone. They now read as the first
team's games against the second ("lakers closest games against the celtics"
already read so). "closest lakers games" sorted by date; it is now by margin.
"lakers vs celtics" keeps its comparison.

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


def _team_rows() -> pd.DataFrame:
    # The default season, as the questions name none.
    return pd.read_csv(_RAW / "team_game_stats" / "2025-26_regular_season.csv")


def _ok(query: str):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.to_dict()["sections"]


@pytest.mark.parametrize(
    "query",
    ["closest lakers celtics games", "closest games between the lakers and celtics"],
)
def test_closest_games_between_two_teams(query):
    rows = _team_rows()
    games = rows[(rows.team_abbr == "LAL") & (rows.opponent_team_abbr == "BOS")]
    finder = _ok(query)["finder"]
    assert {(r["team_abbr"], r["opponent_team_abbr"]) for r in finder} == {("LAL", "BOS")}
    assert len(finder) == len(games)
    margins = [abs(r["plus_minus"]) for r in finder]
    assert margins == sorted(margins)
    assert margins[0] == games.plus_minus.abs().min()


def test_closest_team_games_sorts_by_margin():
    rows = _team_rows()
    games = rows[rows.team_abbr == "LAL"]
    finder = _ok("closest lakers games")["finder"]
    margins = [abs(r["plus_minus"]) for r in finder]
    assert margins == sorted(margins)
    assert margins[0] == games.plus_minus.abs().min()


def test_pair_games_and_record():
    rows = _team_rows()
    games = rows[(rows.team_abbr == "LAL") & (rows.opponent_team_abbr == "BOS")]
    finder = _ok("lakers celtics games")["finder"]
    assert {(r["team_abbr"], r["opponent_team_abbr"]) for r in finder} == {("LAL", "BOS")}
    assert len(finder) == len(games)
    summary = _ok("lakers celtics record")["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((games.wl == "W").sum()),
        int((games.wl == "L").sum()),
    )


@pytest.mark.parametrize(
    ("query", "route"),
    [
        ("lakers vs celtics", "team_compare"),
        ("compare lakers and celtics", "team_compare"),
        ("lakers and celtics record", "team_compare"),
        ("lakers leading scorer", "season_leaders"),
    ],
)
def test_other_readings_unchanged(query, route):
    assert parse_query(query)["route"] == route
