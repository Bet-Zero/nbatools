"""Player per-game single-season boards rank full seasons, on real data.

Public record: James Harden's 36.1 points per game in 2018-19 is the highest
since 1996-97 (Kobe Bryant's 35.4 in 2005-06 is next).
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_highest_points_per_game_in_a_season():
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("highest points per game in a season since 1997")
    assert result.result_status == "ok", result.metadata
    rows = result.result.to_dict()["sections"]["leaderboard"]
    assert (rows[0]["player_name"], rows[0]["season"]) == ("James Harden", "2018-19")
    assert round(rows[0]["pts_per_game"], 1) == 36.1
    assert (rows[1]["player_name"], rows[1]["season"]) == ("Kobe Bryant", "2005-06")


def test_a_cut_game_list_says_how_many_matched():
    # Public record: Russell Westbrook had 42 triple-doubles in 2016-17.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("Westbrook triple doubles in 2016-17")
    assert result.result_status == "ok", result.metadata
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert any(c.endswith("of 42 matching games shown") for c in result.result.caveats)
