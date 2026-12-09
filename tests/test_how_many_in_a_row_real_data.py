""" "How many games in a row have the X won" on the pinned real data (2026-12-09)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "asked,current",
    [
        ("how many games in a row have the lakers won", "lakers current winning streak"),
        ("how many in a row have the celtics lost", "celtics current losing streak"),
        ("how many straight games has lebron scored 20", "lebron current 20 point streak"),
    ],
)
def test_how_many_in_a_row_is_the_current_streak(asked, current):
    from nbatools.query_service import execute_natural_query

    a, b = execute_natural_query(asked), execute_natural_query(current)
    assert a.result_status == b.result_status == "ok"
    assert a.result.to_dict()["sections"]["streak"] == b.result.to_dict()["sections"]["streak"]
