""" "who scored 30 for the lakers at least 3 times 2024-25" on the pinned real
data (2026-12-11): the Lakers players' game list (a separate route) grouped
by player and cut at the count."""

from collections import Counter

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _sections(query: str) -> dict:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.result.to_dict()["sections"]


def _per_player(team_query: str) -> Counter:
    return Counter(row["player_name"] for row in _sections(team_query)["finder"])


def _board(query: str) -> dict[str, int]:
    rows = _sections(query)["leaderboard"]
    return {row["player_name"]: int(row["games_pts_30+"]) for row in rows}


@pytest.mark.parametrize(
    "query,team_query,low,high",
    [
        (
            "who scored 30 for the lakers at least 3 times 2024-25",
            "lakers players with 30 point games 2024-25",
            3,
            None,
        ),
        (
            "celtics players with exactly 2 30 point games 2024-25",
            "celtics players with 30 point games 2024-25",
            2,
            2,
        ),
    ],
)
def test_team_count_is_the_team_game_list_grouped(query, team_query, low, high):
    counts = _per_player(team_query)
    expected = {name: n for name, n in counts.items() if n >= low and (high is None or n <= high)}
    assert expected
    assert _board(query) == expected


def test_who_for_the_team_is_the_team_players_list():
    assert _per_player("who scored 30 for the lakers 2024-25") == _per_player(
        "lakers players with 30 point games 2024-25"
    )
