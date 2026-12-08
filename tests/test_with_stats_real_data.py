""" "with stats" on the pinned real data (2026-12-08)."""

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_lebron_last_10_games_with_stats_in_2017_18():
    # Public record: LeBron played all 82 games in 2017-18; the last was on
    # 2018-04-11. "with stats" names no teammate, so his last 10 are shown.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("lebron last 10 games with stats in 2017-18")
    assert result.result_status == "ok", result.metadata
    assert not result.metadata.get("with_player")
    sections = result.result.to_dict()["sections"]
    games = sections.get("game_log") or sections.get("finder")
    assert len(games) == 10
    assert max(str(game["game_date"])[:10] for game in games) == "2018-04-11"
