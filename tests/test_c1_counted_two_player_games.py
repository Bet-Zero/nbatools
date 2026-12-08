""" "3 LeBron and Luka games" is not answered with LeBron alone (2026-12-08).

"LeBron and Luka games" already refuses as two players, which this list
cannot combine. With a count, a request word or "+" ("3 ...", "show me
3 ...", "last 5 ...") the check was skipped, so Luka was dropped and LeBron's
games came back. One player's counted list and a teammate filter still answer.
"""

import pytest

from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query",
    [
        "3 lebron and luka games",
        "show me 3 lebron and luka games",
        "show lebron and luka games",
        "give me 5 lebron and luka games with 30 points",
        "last 5 lebron and luka games",
        "can you show me 3 lebron and luka games",
        "please show me 3 lebron and luka games",
        "pull up 3 lebron and luka games",
        "top 5 lebron and luka games",
        "5 lebron + luka games",
    ],
)
def test_two_players_with_a_count_refuse(query):
    result = execute_natural_query(query)
    assert result.result_status == "no_result"
    assert "two_players" in (result.metadata.get("unsupported_filters") or [])


def test_one_player_counted_list_answers():
    result = execute_natural_query("show 10 lebron games")
    assert result.result_status == "ok"
    assert len(result.result.to_dict()["sections"]["finder"]) == 10


@pytest.mark.parametrize(
    "query",
    ["top 5 lebron games", "show me lebron and the lakers games", "5 lebron games and 10 rebounds"],
)
def test_one_player_still_answers(query):
    assert execute_natural_query(query).result_status == "ok"


def test_a_teammate_after_with_answers():
    result = execute_natural_query("show me 5 lebron games with anthony davis")
    assert result.result_status == "ok", result.metadata
    assert result.metadata.get("with_player") == "Anthony Davis"


def test_a_comma_does_not_join_two_players():
    # "Without Davis, LeBron games": one player and a condition.
    result = execute_natural_query("without anthony davis, lebron james games in 2025-26")
    assert "two_players" not in (result.metadata.get("unsupported_filters") or [])
