"""Full one-season game lists on the pinned real data (2026-12-08)."""

import re

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_westbrook_2016_17_lists_all_42_triple_doubles():
    # Public record: Westbrook had 42 triple-doubles in the 2016-17 regular season.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("Westbrook triple doubles in 2016-17")
    assert result.route == "player_game_finder", result.metadata
    assert len(result.result.to_dict()["sections"]["finder"]) == 42


def test_every_season_list_keeps_the_25_most_recent():
    # Kobe never played in the current season, so the list covers every
    # season, which is too long to show whole: 25 of them, and a note.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("kobe games with 40 points")
    assert result.result_status == "ok", result.metadata
    assert result.metadata["start_season"] == "1996-97"
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    # A stat bar lists in points order, so the note is "25 of N".
    caveats = result.result.caveats
    assert any(re.fullmatch(r"25 of \d+ matching games shown", c) for c in caveats), caveats
