"""'best defensive team' on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_best_defensive_team_2024_25_is_okc():
    # Public record: Oklahoma City had the league's best defensive rating in
    # 2024-25. The value is checked against the raw team-season file.
    from nbatools.data_source import data_read_csv
    from nbatools.query_service import execute_natural_query

    frame = data_read_csv("raw/team_season_advanced/2024-25_regular_season.csv")
    result = execute_natural_query("best defensive team in 2024-25")
    assert result.result_status == "ok", result.metadata
    first = result.result.to_dict()["sections"]["leaderboard"][0]
    assert first["team_abbr"] == "OKC"
    assert first["def_rating"] == pytest.approx(frame["def_rating"].min())


def test_a_place_question_is_refused():
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("best pizza in boston")
    assert result.result_status != "ok"
    assert not result.to_dict()["sections"]
