""" "how many times have the Warriors beaten the Cavs in the Finals" on real data."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_warriors_cavs_finals_series():
    # Public record: four straight Finals, 2015-2018. Golden State won 2015
    # (4-2), 2017 (4-1) and 2018 (4-0); Cleveland won 2016 (4-3).
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("how many times have the warriors beaten the cavs in the finals")
    assert result.route == "playoff_matchup_history", result.metadata
    assert result.result_status == "ok", result.metadata
    sections = result.result.to_dict()["sections"]
    warriors, cavs = sections["summary"]
    assert (warriors["series_won"], warriors["wins"], warriors["losses"]) == (3, 15, 7)
    assert (cavs["series_won"], cavs["wins"], cavs["losses"]) == (1, 7, 15)
    winners = {row["season"]: row["series_winner"] for row in sections["comparison"]}
    assert winners == {"2014-15": "GSW", "2015-16": "CLE", "2016-17": "GSW", "2017-18": "GSW"}


def test_heat_spurs_split_their_finals():
    # Public record: Miami won the 2013 Finals 4-3, San Antonio the 2014 Finals 4-1.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("how many times did the heat beat the spurs in the finals")
    assert result.route == "playoff_matchup_history", result.metadata
    heat, spurs = result.result.to_dict()["sections"]["summary"]
    assert (heat["series_won"], spurs["series_won"]) == (1, 1)
