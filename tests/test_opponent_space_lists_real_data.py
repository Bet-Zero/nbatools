""" "Lakers allowed 110 points 45 rebounds" on the pinned real data (2026-12-09):
the same games as the "and" wording."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "asked,spelled_out",
    [
        (
            "lakers allowed 110 points 45 rebounds 2024-25",
            "lakers allowed 110 points and 45 rebounds 2024-25",
        ),
        (
            "celtics conceded 115 points 15 threes 2024-25",
            "celtics allowed 115 points and 15 threes 2024-25",
        ),
    ],
)
def test_same_games_as_the_and_wording(asked, spelled_out):
    from nbatools.query_service import execute_natural_query

    a, b = execute_natural_query(asked), execute_natural_query(spelled_out)
    assert a.result_status == b.result_status == "ok", (a.result_reason, b.result_reason)
    ids = [{r["game_id"] for r in x.result.to_dict()["sections"]["finder"]} for x in (a, b)]
    assert ids[0] and ids[0] == ids[1]
