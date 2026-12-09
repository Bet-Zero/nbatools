""" "30 piece and 10 boards" and "30 points 10 rebounds" on the pinned real data
(2026-12-09): the same games as the spelled-out "and" wording."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "asked,spelled_out",
    [
        (
            "lebron 30 piece and 10 boards 2024-25",
            "lebron games with 30 points and 10 rebounds 2024-25",
        ),
        (
            "lebron 25 points 8 rebounds 2024-25",
            "lebron games with 25 points and 8 rebounds 2024-25",
        ),
        (
            "jokic 20 points 10 boards 10 dimes 2024-25",
            "jokic games with 20 points, 10 rebounds and 10 assists 2024-25",
        ),
    ],
)
def test_same_games_as_the_spelled_out_wording(asked, spelled_out):
    from nbatools.query_service import execute_natural_query

    a, b = execute_natural_query(asked), execute_natural_query(spelled_out)
    assert a.result_status == b.result_status == "ok", (a.result_reason, b.result_reason)
    ids = [{r["game_id"] for r in x.result.to_dict()["sections"]["finder"]} for x in (a, b)]
    assert ids[0] and ids[0] == ids[1]
