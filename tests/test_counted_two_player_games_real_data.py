""" "3 LeBron and Luka games" on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query",
    ["3 lebron james and luka doncic games", "show me 5 lebron and luka games in 2024-25"],
)
def test_two_players_with_a_count_refuse(query):
    # Never LeBron's games alone.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(query)
    assert result.result_status == "no_result"
    assert "two_players" in result.metadata["unsupported_filters"]
