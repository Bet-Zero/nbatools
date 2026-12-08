"""A player's game list with a stat bar and no season named.

"Kobe games with 80+ points" found nothing: with no season named it searched
only the current season. Owner decision (2026-12-07): search the current
season first, and every season when it has no such game. A named season,
"this season", "last 10" or a date window keeps its own scope. Expected
values are counted from the fixture's LeBron James rows.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

CURRENT = "2025-26"  # the fixture's latest regular season


def _ask(query: str):
    from nbatools.query_service import execute_natural_query

    return execute_natural_query(query)


def _dates(result) -> list[str]:
    rows = result.result.to_dict()["sections"].get("finder") or []
    return sorted(str(row["game_date"])[:10] for row in rows)


@pytest.mark.parametrize(
    ("query", "games"),
    [
        # 2025-26 has none; 2024-25 has one 40-point game (41).
        ("LeBron James games with 40 points", 1),
        # 2025-26 has none; 2023-24 and 2024-25 have one each.
        ("LeBron James games with 13 assists", 2),
    ],
)
def test_none_this_season_searches_every_season(query, games):
    result = _ask(query)
    assert result.result_status == "ok", result.metadata
    assert len(_dates(result)) == games
    meta = result.metadata
    assert meta["season"] is None
    assert (meta["start_season"], meta["end_season"]) == ("1996-97", CURRENT)
    notes = " ".join([*result.result.notes, *(meta.get("notes") or [])])
    assert f"no such game in {CURRENT}" in notes


def test_a_game_this_season_keeps_the_current_season():
    # 2025-26 has two 35-point games; the other seasons' eight are not added.
    result = _ask("LeBron James games with 35 points")
    assert result.result_status == "ok"
    assert len(_dates(result)) == 2
    assert result.metadata["season"] == CURRENT
    assert not result.metadata.get("start_season")


def test_none_anywhere_says_none_across_every_season():
    result = _ask("LeBron James games with 50 points")
    assert (result.result_status, result.result_reason) == ("no_result", "no_match")
    assert result.metadata["start_season"] == "1996-97"


@pytest.mark.parametrize(
    "query",
    [
        f"LeBron James games with 40 points in {CURRENT}",
        "LeBron James games with 40 points this season",
        "LeBron James 40 point games last 10",
    ],
)
def test_a_named_scope_is_not_widened(query):
    result = _ask(query)
    assert result.result_status == "no_result", (query, result.metadata)
    assert result.metadata.get("start_season") != "1996-97"


def test_playoff_wording_falls_back_without_the_stale_default_note():
    # LeBron's fixture playoff rows have no 40-point game in 2025-26.
    result = _ask("LeBron James playoff games with 40 points")
    meta = result.metadata
    assert meta["start_season"] == "1996-97"
    notes = [*result.result.notes, *(meta.get("notes") or [])]
    assert not any(note.startswith("no season specified") for note in notes), notes


def test_an_opponent_game_this_season_keeps_the_current_season():
    # Owner rule extended to "stats vs <team>" (2026-12-08), which reads as his
    # averages against them. The fixture has 12 LeBron games against Boston in 2025-26.
    result = _ask("LeBron James stats vs the Celtics")
    assert result.result_status == "ok"
    (summary,) = result.result.to_dict()["sections"]["summary"]
    assert summary["games"] == 12
    assert result.metadata["season"] == "2025-26"
