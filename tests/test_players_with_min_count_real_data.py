""" "players with at least 3 30 point games 2024-25" on the pinned real data
(2026-12-10): every player from the uncounted list with three or more, none
cut off at ten."""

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
    "counted,uncounted,at_least",
    [
        (
            "players with at least 3 30 point games 2024-25",
            "players with 30 point games 2024-25",
            3,
        ),
        (
            "players with 30 points and 10 rebounds in 3 or more games 2024-25",
            "players with 30 points and 10 rebounds in 2024-25",
            3,
        ),
        (
            "players with 3 or more triple doubles 2024-25",
            "players with a triple double 2024-25",
            3,
        ),
    ],
)
def test_counted_list_is_the_uncounted_list_cut_at_the_count(counted, uncounted, at_least):
    full = _board(uncounted)
    expected = {name: n for name, n in full.items() if n >= at_least}
    assert expected and len(expected) < len(full)
    assert _board(counted) == expected


def test_list_is_not_cut_at_ten():
    # More than ten players scored 30 at least three times in 2024-25.
    assert len(_board("players with at least 3 30 point games 2024-25")) > 10


def test_who_had_wording_matches_players_with():
    assert _board("who had 30 points and 10 rebounds at least 3 times 2024-25") == _board(
        "players with 30 points and 10 rebounds in 3 or more games 2024-25"
    )


def test_who_scored_wording_matches_players_with():
    assert _board("who scored 30 in at least 3 games 2024-25") == _board(
        "players with at least 3 30 point games 2024-25"
    )
