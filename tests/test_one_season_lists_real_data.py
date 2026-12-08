"""Full one-season game lists on the pinned real data (2026-12-08)."""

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
    # season, which is too long to show whole: the 25 most recent, and a note.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("kobe games with 40 points")
    assert result.result_status == "ok", result.metadata
    assert result.metadata["start_season"] == "1996-97"
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    caveats = result.result.caveats
    assert any("matching games shown" in caveat for caveat in caveats), (
        caveats,
        result.result.metadata,
    )
