""" "How many consecutive games has Curry made a three" on the pinned real data
(2026-12-09): the same longest run as "1+ threes"."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_same_longest_run_as_one_plus_threes():
    from nbatools.query_service import execute_natural_query

    a = execute_natural_query("how many consecutive games has curry made a three 2024-25")
    b = execute_natural_query("curry longest streak of 1+ threes 2024-25")
    assert a.result_status == b.result_status == "ok", (a.result_reason, b.result_reason)
    keys = ("player_name", "streak_length", "start_date", "end_date")
    rows = [x.result.to_dict()["sections"]["streak"][0] for x in (a, b)]
    assert [rows[0][k] for k in keys] == [rows[1][k] for k in keys]
