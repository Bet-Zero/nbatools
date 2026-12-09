""" "LeBron and AD both scored 30" on the pinned real data (2026-12-09)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query", ["lebron and anthony davis both scored 30", "both kobe and shaq scored 30"]
)
def test_two_players_in_one_game_refuses(query):
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(query)
    assert result.result_status != "ok"
    assert any("two_players" in note for note in result.metadata.get("notes") or [])


def test_one_players_two_conditions_still_answers():
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("lebron had both 30 points and 10 rebounds in 2017-18")
    assert result.result_status == "ok"
    rows = result.result.to_dict()["sections"]["finder"]
    assert rows and all(r["pts"] >= 30 and r["reb"] >= 10 for r in rows)
