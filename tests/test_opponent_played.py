"""Opponent played-checks that name an unread person or a player stat stay refused.

Which side a named player is read on comes from box scores; see
tests/test_box_score_participation.py.
"""

import pytest

pytestmark = pytest.mark.fixture_data


@pytest.mark.parametrize(
    "clause",
    [
        "with Jayson Tatum and Blorg playing",
        "with Jayson Tatum playing and Blorg playing",
        "when Jayson Tatum and Blorg play",
        "with Jayson Tatum, and Blorg playing",
        "with Jayson Tatum, Blorg playing",
        "with Jayson Tatum playing, Blorg plays",
        "with Jayson Tatum and Blorg",
        "with Blorg and Jayson Tatum playing",
    ],
)
def test_unresolved_extra_person_cannot_be_consumed_as_one_player(clause):
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(f"Lakers record against Celtics {clause} in 2023-24")
    assert result.result_status != "ok"
    assert not result.result.to_dict()["sections"]


@pytest.mark.parametrize("clause", ["with Jayson Tatum playing", "when Jayson Tatum plays"])
def test_player_owned_pronoun_stat_cannot_become_a_team_stat(clause):
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(
        f"Lakers record against Celtics {clause} and he scores at least 24 in 2023-24"
    )
    assert result.result_status == "no_result"
    assert not result.result.to_dict()["sections"]
