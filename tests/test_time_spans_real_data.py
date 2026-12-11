""" "lebron points per game over the last year", "lakers record over the last 12
months" and "compare lebron 2023-24 to 2024-25" on the pinned real data,
worked out from the raw game rows. The 365-day window runs back from the
data's last day, so it takes in both the current season and the one before."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _execute(query: str):
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed


def _window_rows(kind: str, executed) -> pd.DataFrame:
    meta = executed.metadata
    start, end = meta["start_date"], meta["end_date"]
    assert (date.fromisoformat(end) - date.fromisoformat(start)).days == 364
    seasons = [meta["start_season"], meta["end_season"]]
    assert seasons[0] != seasons[1]
    rows = pd.concat(
        [data_read_csv(f"raw/{kind}/{season}_regular_season.csv") for season in seasons]
    )
    dates = pd.to_datetime(rows["game_date"]).dt.date.astype(str)
    return rows[(dates >= start) & (dates <= end)]


def test_lebron_points_per_game_over_the_last_year():
    executed = _execute("lebron points per game over the last year")
    assert executed.route == "player_game_summary"
    rows = _window_rows("player_game_stats", executed)
    lebron = rows[rows["player_name"] == "LeBron James"]
    assert lebron["season"].nunique() == 2
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(lebron)
    assert summary["pts_avg"] == pytest.approx(lebron["pts"].mean(), abs=0.05)


def test_lakers_record_over_the_last_12_months():
    executed = _execute("lakers record over the last 12 months")
    assert executed.route == "team_record"
    rows = _window_rows("team_game_stats", executed)
    lakers = rows[rows["team_abbr"] == "LAL"]
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((lakers["wl"] == "W").sum()),
        int((lakers["wl"] == "L").sum()),
    )


def test_compare_lebron_2023_24_to_2024_25():
    executed = _execute("compare lebron 2023-24 to 2024-25")
    assert executed.route == "player_split_summary"
    expected = []
    for season in ("2023-24", "2024-25"):
        rows = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
        expected.append(int((rows["player_name"] == "LeBron James").sum()))
    split = executed.result.to_dict()["sections"]["split_comparison"]
    assert [int(row["games"]) for row in split] == expected
