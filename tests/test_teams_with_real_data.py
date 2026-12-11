""" "teams with 120 point games 2024-25" on the pinned real data (2026-12-11):
every team with one, not cut at ten, and the counted list is that list cut at
the count."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _board(query: str) -> dict[str, int]:
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    assert executed.route == "team_occurrence_leaders"
    rows = executed.result.to_dict()["sections"]["leaderboard"]
    column = next(c for c in rows[0] if c.startswith("games_") and c != "games_played")
    return {row["team_abbr"]: int(row[column]) for row in rows}


def test_every_team_not_ten():
    # Every NBA team scored 120 at least once in 2024-25.
    assert len(_board("teams with 120 point games 2024-25")) == 30


def test_counted_list_is_the_full_list_cut_at_the_count():
    full = _board("teams with 120 point games 2024-25")
    expected = {team: n for team, n in full.items() if n >= 20}
    assert expected and len(expected) < len(full)
    assert _board("teams with at least 20 120 point games 2024-25") == expected


def test_singular_three_reads_like_threes():
    assert _board("teams with 20 three games 2024-25") == _board(
        "teams with 20 three pointer games 2024-25"
    )
