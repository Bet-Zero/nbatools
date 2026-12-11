""" "who on the lakers scored 30 2024-25", "which lakers scored 30 against the
celtics 2024-25" and "who scored 30 for the lakers the most times 2024-25" on
the pinned real data (2026-12-11), worked out from the raw player_game_stats
rows."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _raw():
    return data_read_csv("raw/player_game_stats/2024-25_regular_season.csv", dtype={"game_id": str})


def _sections(query: str) -> dict:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.result.to_dict()["sections"]


def test_who_on_the_lakers_scored_30():
    raw = _raw()
    hits = raw[(raw.team_abbr == "LAL") & (raw.pts >= 30)]
    expected = sorted(zip(hits.player_name, hits.game_id.astype(int)))
    assert expected
    rows = _sections("who on the lakers scored 30 2024-25")["finder"]
    assert sorted((r["player_name"], int(r["game_id"])) for r in rows) == expected


def test_which_lakers_scored_30_against_the_celtics():
    raw = _raw()
    hits = raw[(raw.team_abbr == "LAL") & (raw.opponent_team_abbr == "BOS") & (raw.pts >= 30)]
    expected = sorted(zip(hits.player_name, hits.game_id.astype(int)))
    query = "which lakers scored 30 against the celtics 2024-25"
    if not expected:
        from nbatools.query_service import execute_natural_query

        assert execute_natural_query(query).result_status == "no_result"
        return
    rows = _sections(query)["finder"]
    assert sorted((r["player_name"], int(r["game_id"])) for r in rows) == expected


def test_the_most_times_ranks_lakers_players():
    raw = _raw()
    counts = raw[(raw.team_abbr == "LAL") & (raw.pts >= 30)].groupby("player_name").size()
    rows = _sections("who scored 30 for the lakers the most times 2024-25")["leaderboard"]
    assert {r["player_name"]: int(r["games_pts_30+"]) for r in rows} == {
        name: int(n) for name, n in counts.items()
    }
