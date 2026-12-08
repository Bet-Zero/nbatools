""" "how many Finals games ..." on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_warriors_finals_wins_over_the_cavs():
    # Public record: Golden State went 4-2, 3-4, 4-1 and 4-0 against Cleveland
    # in the 2015-2018 Finals, 15 wins.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("how many finals games have the warriors beaten the cavs")
    assert result.result_status == "ok", result.metadata
    assert result.result.to_dict()["sections"]["count"] == [{"count": 15}]


def test_lebron_finals_games_played():
    # Public record: 55 Finals games (2007 4, 2011 6, 2012 5, 2013 7, 2014 5,
    # 2015 6, 2016 7, 2017 5, 2018 4, 2020 6).
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("how many finals games has lebron played")
    assert result.result_status == "ok", result.metadata
    assert result.result.to_dict()["sections"]["count"] == [{"count": 55}]
