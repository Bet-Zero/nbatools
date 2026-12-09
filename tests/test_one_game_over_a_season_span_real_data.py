""" "last time ... from <season> to <season>" on the pinned real data (2026-12-09)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _finder(query: str) -> list[dict]:
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason)
    return result.result.to_dict()["sections"]["finder"]


def test_last_time_over_a_span_is_the_newest_game_of_its_last_season():
    # LeBron scored 30+ in 2017-18; the span's newest such game is that
    # season's newest, the same game a one-season question gives.
    span = _finder("last time lebron scored 30 from 2016-17 to 2017-18")
    one = _finder("last time lebron scored 30 in 2017-18")
    assert len(span) == len(one) == 1
    assert str(span[0]["game_date"])[:10] == str(one[0]["game_date"])[:10]
    assert span[0]["pts"] >= 30


def test_first_time_over_a_span_is_the_oldest_game_of_its_first_season():
    span = _finder("first time lebron scored 30 from 2016-17 to 2017-18")
    one = _finder("first time lebron scored 30 in 2016-17")
    assert len(span) == len(one) == 1
    assert str(span[0]["game_date"])[:10] == str(one[0]["game_date"])[:10]
