""" "Pistons record since January" and "LeBron stats in March" in mid-December
read the most recent January and March, worked out from the raw game rows.

The clock is set to 2025-12-15 (real-data tests serve 2025-26 as the latest
season), so January and March are those of 2025, in 2024-25."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.fixture(autouse=True)
def _mid_season_clock(monkeypatch):
    from nbatools.commands import _seasons

    monkeypatch.setattr(_seasons, "_detroit_today", lambda: date(2025, 12, 15))


def _execute(query: str):
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", (executed.result_reason, executed.metadata)
    return executed


def _rows(kind: str, seasons, start: str, end: str) -> pd.DataFrame:
    rows = pd.concat(
        [data_read_csv(f"raw/{kind}/{season}_regular_season.csv") for season in seasons]
    )
    dates = pd.to_datetime(rows["game_date"]).dt.date.astype(str)
    return rows[(dates >= start) & (dates <= end)]


def test_pistons_record_since_january():
    executed = _execute("pistons record since january")
    assert executed.route == "team_record"
    # "Since" has no end: every loaded game from January 1 (the pinned data
    # holds all of 2025-26, past the test clock).
    rows = _rows("team_game_stats", ("2024-25", "2025-26"), "2025-01-01", "9999-12-31")
    pistons = rows[rows["team_abbr"] == "DET"]
    assert pistons["season"].nunique() == 2
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((pistons["wl"] == "W").sum()),
        int((pistons["wl"] == "L").sum()),
    )


def test_lebron_points_per_game_in_march():
    executed = _execute("lebron points per game in march")
    rows = _rows("player_game_stats", ("2024-25",), "2025-03-01", "2025-03-31")
    lebron = rows[rows["player_name"] == "LeBron James"]
    assert len(lebron)
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(lebron)
    assert summary["pts_avg"] == pytest.approx(lebron["pts"].mean(), abs=0.05)


def test_lebron_stats_in_march_are_his_march_averages():
    # "stats", not "points per game": still his March summary, not a game list.
    executed = _execute("lebron stats in march 2025")
    assert executed.route == "player_game_summary"
    rows = _rows("player_game_stats", ("2024-25",), "2025-03-01", "2025-03-31")
    lebron = rows[rows["player_name"] == "LeBron James"]
    assert len(lebron)
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(lebron)
    assert summary["pts_avg"] == pytest.approx(lebron["pts"].mean(), abs=0.05)
