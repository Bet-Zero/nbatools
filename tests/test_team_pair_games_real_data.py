""" "closest lakers celtics games in 2024-25" and "lakers celtics record
2024-25" on the real data: the Lakers' games against Boston, worked out from
the raw team game rows."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _games():
    raw = data_read_csv("raw/team_game_stats/2024-25_regular_season.csv")
    return raw[(raw.team_abbr == "LAL") & (raw.opponent_team_abbr == "BOS")]


def _sections(query: str) -> dict:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.result.to_dict()["sections"]


def test_closest_lakers_celtics_games():
    games = _games()
    finder = _sections("closest lakers celtics games in 2024-25")["finder"]
    assert {(r["team_abbr"], r["opponent_team_abbr"]) for r in finder} == {("LAL", "BOS")}
    assert len(finder) == len(games)
    margins = [abs(r["plus_minus"]) for r in finder]
    assert margins == sorted(margins)


def test_lakers_celtics_record():
    games = _games()
    summary = _sections("lakers celtics record 2024-25")["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((games.wl == "W").sum()),
        int((games.wl == "L").sum()),
    )
