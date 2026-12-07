"""A player's game list with a stat bar and no season, on real data.

Companion to ``test_c1_no_season_game_lists.py`` (fixture). Expected games
are public record: Kobe Bryant's 81 (2006-01-22), Devin Booker's 70
(2017-03-24) and Joel Embiid's 70 (2024-01-22) are each the player's only
regular-season game at that mark.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    ("query", "date", "points"),
    [
        ("Kobe Bryant games with 80+ points", "2006-01-22", 81),
        ("Devin Booker games scoring 70 or more", "2017-03-24", 70),
        ("Joel Embiid games with 70 points", "2024-01-22", 70),
    ],
)
def test_no_season_named_finds_the_career_game(query, date, points):
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(query)
    assert result.result_status == "ok", result.metadata
    rows = result.result.to_dict()["sections"]["finder"]
    assert [(str(row["game_date"])[:10], int(row["pts"])) for row in rows] == [(date, points)]
    assert result.metadata["start_season"] == "1996-97"
