""" "First time ..." questions on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _one(query: str) -> dict:
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(query)
    assert result.result_status == "ok", result.metadata
    (game,) = result.result.to_dict()["sections"]["finder"]
    return game


def test_lebron_first_triple_double():
    # Public record: LeBron's first career triple double was at Portland on
    # 2005-01-19.
    game = _one("lebron first triple double")
    assert str(game["game_date"])[:10] == "2005-01-19"
    assert game["opponent_team_abbr"] == "POR"


def test_first_time_kobe_scored_80():
    # Public record: Kobe's 81 against Toronto on 2006-01-22.
    game = _one("first time kobe scored 80")
    assert str(game["game_date"])[:10] == "2006-01-22"
    assert game["pts"] == 81
