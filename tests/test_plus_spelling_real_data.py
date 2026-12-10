""" "LeBron 30-plus point games" on the pinned real data (2026-12-10): the
same games as "30+"."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "asked,symbol",
    [
        ("lebron 30-plus point games 2024-25", "lebron 30+ point games 2024-25"),
        ("curry 5 plus threes 2024-25", "curry 5+ threes 2024-25"),
    ],
)
def test_same_games_as_the_symbol(asked, symbol):
    from nbatools.query_service import execute_natural_query

    a, b = execute_natural_query(asked), execute_natural_query(symbol)
    assert a.result_status == b.result_status == "ok", (a.result_reason, b.result_reason)
    ids = [{r["game_id"] for r in x.result.to_dict()["sections"]["finder"]} for x in (a, b)]
    assert ids[0] and ids[0] == ids[1]
