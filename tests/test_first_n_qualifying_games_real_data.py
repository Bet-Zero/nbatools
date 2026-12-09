""" "LeBron's first 3 30 point games" on the pinned real data (2026-12-09): the
earliest three, starting with his first 30 point game."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_first_three_start_at_his_first_and_run_forward():
    from nbatools.query_service import execute_natural_query

    three = execute_natural_query("lebron first 3 30 point games")
    first = execute_natural_query("lebron first 30 point game")
    assert three.result_status == first.result_status == "ok"
    rows = three.result.to_dict()["sections"]["finder"]
    one = first.result.to_dict()["sections"]["finder"]
    dates = [str(r["game_date"])[:10] for r in rows]
    assert len(rows) == 3 and dates == sorted(dates)
    assert all(r["pts"] >= 30 for r in rows)
    assert rows[0]["game_id"] == one[0]["game_id"]
