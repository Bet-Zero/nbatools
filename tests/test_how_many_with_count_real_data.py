""" "how many players had (exactly) 3 30 point games 2024-25" on the pinned
real data (2026-12-11): the count is the length of the matching "players
with" list."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _execute(query: str):
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.result.to_dict()["sections"]


def _board(query: str) -> dict[str, int]:
    rows = _execute(query)["leaderboard"]
    column = next(
        c
        for c in rows[0]
        if (c.startswith("games_") and c != "games_played") or c.endswith("doubles")
    )
    return {row["player_name"]: int(row[column]) for row in rows}


def _count(query: str) -> int:
    return int(_execute(query)["count"][0]["count"])


def test_at_least_count_is_the_list_length():
    board = _board("players with at least 3 30 point games 2024-25")
    assert _count("how many players had 3 30 point games 2024-25") == len(board)
    assert _count("how many players had at least 3 30 point games 2024-25") == len(board)


def test_exact_count_is_the_list_cut_to_it():
    board = _board("players with at least 3 30 point games 2024-25")
    expected = sum(1 for n in board.values() if n == 3)
    assert expected
    assert _count("how many players had exactly 3 30 point games 2024-25") == expected


def test_exact_triple_double_count():
    board = _board("players with 2 or more triple doubles 2024-25")
    expected = sum(1 for n in board.values() if n == 2)
    assert _count("how many players had exactly 2 triple doubles 2024-25") == expected
