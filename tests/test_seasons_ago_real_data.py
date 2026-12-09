""" "N years ago" on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_two_seasons_ago_is_two_before_the_current_season():
    from nbatools.commands._seasons import default_end_season, int_to_season, season_to_int
    from nbatools.query_service import execute_natural_query

    expected = int_to_season(season_to_int(default_end_season("Regular Season")) - 2)
    ago = execute_natural_query("lakers record 2 years ago")
    named = execute_natural_query(f"lakers record in {expected}")
    assert ago.result_status == named.result_status == "ok"
    assert ago.metadata["season"] == expected
    assert (
        ago.result.to_dict()["sections"]["summary"] == named.result.to_dict()["sections"]["summary"]
    )
