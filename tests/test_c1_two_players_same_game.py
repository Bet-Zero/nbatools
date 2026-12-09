""" "LeBron and AD both scored 30" refuses instead of listing LeBron alone
(2026-12-09).

Two named players reaching a bar in the same game isn't answered yet. Every
wording read the first name only and listed LeBron's 30-point games, as if AD
were not in the question. Like "3 LeBron and Luka games" (#771), it now
refuses and names the reason.
"""

import pytest

from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query",
    [
        "lebron and ad both scored 30",
        "games where lebron and ad both scored 30",
        "both lebron and ad scored 30",
        "both lebron and anthony davis scored 30",
        "games lebron and ad each scored 30",
        "lebron and ad scored 30 in the same game",
        "lakers games where lebron and ad both scored 30",
        "how many games did lebron and ad both score 30",
        "lebron and ad both scored 30 in 2024-25",
    ],
)
def test_two_players_in_one_game_refuses(query):
    result = execute_natural_query(query)
    assert result.result_status != "ok", query
    assert any("two_players" in note for note in result.metadata.get("notes") or []), query


@pytest.mark.parametrize(
    "query",
    [
        # One player's two conditions, or a player and a team.
        "lebron had both 30 points and 10 rebounds",
        "lebron 30 points and 10 rebounds",
        "lebron and the lakers both won",
        "lebron stats with ad",
    ],
)
def test_one_player_or_a_player_and_a_team_is_still_answered(query):
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason)
    assert not any("two_players" in note for note in result.metadata.get("notes") or [])
