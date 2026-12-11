""" "who scored 40 on the lakers 2024-25" and "lebron scored 30 on the
warriors 2024-25" on the pinned real data (2026-12-11): every 40-point game
against the Lakers (30-point LeBron games against Golden State), worked out
from the raw player_game_stats rows."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _raw():
    return data_read_csv("raw/player_game_stats/2024-25_regular_season.csv", dtype={"game_id": str})


def _rows(query: str, section: str) -> list[dict]:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.result.to_dict()["sections"][section]


def test_who_scored_40_on_the_lakers():
    raw = _raw()
    hits = raw[(raw.pts >= 40) & (raw.opponent_team_abbr == "LAL")]
    expected = sorted(zip(hits.player_name, hits.game_id.astype(int)))
    assert expected
    rows = _rows("who scored 40 on the lakers 2024-25", "leaderboard")
    assert sorted((r["player_name"], int(r["game_id"])) for r in rows) == expected


def test_lebron_scored_30_on_the_warriors():
    raw = _raw()
    hits = raw[
        (raw.player_name == "LeBron James") & (raw.pts >= 30) & (raw.opponent_team_abbr == "GSW")
    ]
    expected = sorted(hits.game_id.astype(int))
    assert expected
    rows = _rows("lebron scored 30 on the warriors 2024-25", "finder")
    assert sorted(int(r["game_id"]) for r in rows) == expected


def test_a_team_he_played_for_stays_his_team():
    # Luka played for Dallas and the Lakers in 2024-25: "on the lakers" is
    # his Lakers games, not games against them.
    raw = _raw()
    hits = raw[(raw.player_name == "Luka Dončić") & (raw.pts >= 30) & (raw.team_abbr == "LAL")]
    expected = sorted(hits.game_id.astype(int))
    assert expected
    rows = _rows("luka scored 30 on the lakers 2024-25", "finder")
    assert sorted(int(r["game_id"]) for r in rows) == expected
