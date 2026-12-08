"""Two-player comparison wording against the real 1996-97+ player data.

Companion to ``test_c1_player_choice_comparison.py`` (fixture). Expected
names are public record: Michael Jordan played 1996-97 to 2002-03, and Jaylen
Brown and Bruce Brown both played in 2025-26.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _run(query: str):
    from nbatools.query_service import execute_natural_query

    return execute_natural_query(query)


def test_full_names_compare_both_players():
    result = _run("compare lebron and michael jordan")
    assert result.result_status == "ok", (result.result_reason, result.result.notes)
    assert result.route == "player_compare"
    names = {row["player_name"] for row in result.result.to_dict()["sections"]["summary"]}
    assert names == {"LeBron James", "Michael Jordan"}


@pytest.mark.parametrize(
    ("query", "fragment", "expected_candidates"),
    [
        # Since 2026-12-08 "compare lebron and jordan" is Michael Jordan and
        # "tatum or brown" is Jaylen Brown (tests/test_name_defaults_real_data.py).
        # Public record: Michael Jordan had two teammates named Brown, Randy
        # Brown (Bulls, 1996-98) and Kwame Brown (Wizards, 2001-03), so this
        # side still names no single player.
        (
            "compare michael jordan and brown",
            "brown",
            {"Randy Brown", "Kwame Brown"},
        ),
        (
            "who's better michael jordan or brown",
            "brown",
            {"Randy Brown", "Kwame Brown"},
        ),
    ],
)
def test_an_unclear_name_refuses_and_lists_candidates(query, fragment, expected_candidates):
    result = _run(query)
    assert result.result_status == "no_result"
    assert result.route == "player_compare"
    note = " ".join(result.result.notes)
    assert f"'{fragment}'" in note
    for name in expected_candidates:
        assert name in note, (name, note)
