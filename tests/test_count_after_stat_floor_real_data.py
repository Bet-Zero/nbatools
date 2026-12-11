""" "LeBron 30 points 3+ times" on the pinned real data (2026-12-10): his 30
point games, the same as "lebron 30 points"."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "asked",
    ["lebron 30 points 3+ times 2024-25", "lebron 30 points 3 or more times 2024-25"],
)
def test_same_games_as_the_floor_alone(asked):
    from nbatools.query_service import execute_natural_query

    a, b = execute_natural_query(asked), execute_natural_query("lebron 30 points 2024-25")
    assert a.result_status == b.result_status == "ok", (a.result_reason, b.result_reason)
    ids = [{r["game_id"] for r in x.result.to_dict()["sections"]["finder"]} for x in (a, b)]
    assert ids[0] and ids[0] == ids[1]
