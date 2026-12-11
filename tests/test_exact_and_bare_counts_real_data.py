""" "players with exactly 3 30 point games 2024-25" and "which player had 30
points 3 times 2024-25" on the pinned real data (2026-12-11): the exact count
is the "at least" list cut to that count; the bare count is the "at least"
list."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _board(query: str) -> dict[str, int]:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    assert executed.route == "player_occurrence_leaders"
    rows = executed.result.to_dict()["sections"]["leaderboard"]
    column = next(
        c
        for c in rows[0]
        if (c.startswith("games_") and c != "games_played") or c.endswith("doubles")
    )
    return {row["player_name"]: int(row[column]) for row in rows}


@pytest.mark.parametrize(
    "bare,at_least",
    [
        (
            "which player had 30 points 3 times 2024-25",
            "players with at least 3 30 point games 2024-25",
        ),
        ("players with 3 30 point games 2024-25", "players with at least 3 30 point games 2024-25"),
        ("players with 5 triple doubles 2024-25", "players with 5 or more triple doubles 2024-25"),
    ],
)
def test_bare_count_is_at_least(bare, at_least):
    assert _board(bare) == _board(at_least)


@pytest.mark.parametrize(
    "exact,at_least,count",
    [
        (
            "players with exactly 3 30 point games 2024-25",
            "players with at least 3 30 point games 2024-25",
            3,
        ),
        (
            "who had 30 points exactly 3 times 2024-25",
            "players with at least 3 30 point games 2024-25",
            3,
        ),
        (
            "players with exactly 2 triple doubles 2024-25",
            "players with 2 or more triple doubles 2024-25",
            2,
        ),
    ],
)
def test_exact_count_is_the_at_least_list_cut_to_it(exact, at_least, count):
    expected = {name: n for name, n in _board(at_least).items() if n == count}
    assert expected
    assert _board(exact) == expected
