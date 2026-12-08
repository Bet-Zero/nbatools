"""A game list cut to its row limit says how many games matched (2026-12-08).

"Westbrook triple doubles in 2016-17" listed 25 of his 42 games and said
nothing, so the list read as the whole answer. Expected counts are the
fixture's LeBron James rows.
"""

import pytest

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _ask(query: str):
    from nbatools.query_service import execute_natural_query

    return execute_natural_query(query)


def test_a_cut_list_says_how_many_matched():
    # The fixture has 45 LeBron games with 20+ points in 2025-26.
    result = _ask("LeBron James games with 20 points 2025-26")
    assert result.result_status == "ok"
    assert len(result.result.to_dict()["sections"]["finder"]) == 25
    assert "top 25 of 45 matching games shown" in result.result.caveats


def test_a_whole_list_says_nothing_extra():
    result = _ask("LeBron James games with 40 points")
    assert not any("matching games shown" in c for c in result.result.caveats)
