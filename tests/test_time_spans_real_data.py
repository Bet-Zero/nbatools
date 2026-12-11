""" "lebron points per game over the last year", "lakers record over the last 12
months", "lakers record last 30 days" and "compare lebron 2023-24 to 2024-25"
on the pinned real data, worked out from the raw game rows.

The clock is set to 2025-12-15 so the 365-day window runs from mid-2024-25
into 2025-26 (real-data tests serve 2025-26 as the latest season). "Days"
is also a surname (Darius Days): a team's "last 30 days" stays the team's."""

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


def _window_rows(kind: str, executed, seasons) -> pd.DataFrame:
    meta = executed.metadata
    start, end = meta["start_date"], meta["end_date"]
    rows = pd.concat(
        [data_read_csv(f"raw/{kind}/{season}_regular_season.csv") for season in seasons]
    )
    dates = pd.to_datetime(rows["game_date"]).dt.date.astype(str)
    return rows[(dates >= start) & (dates <= end)]


def test_lebron_points_per_game_over_the_last_year():
    executed = _execute("lebron points per game over the last year")
    assert executed.route == "player_game_summary"
    meta = executed.metadata
    assert (
        date.fromisoformat(meta["end_date"]) - date.fromisoformat(meta["start_date"])
    ).days == 364
    assert (meta["start_season"], meta["end_season"]) == ("2024-25", "2025-26")
    rows = _window_rows("player_game_stats", executed, ("2024-25", "2025-26"))
    lebron = rows[rows["player_name"] == "LeBron James"]
    assert lebron["season"].nunique() == 2
    summary = executed.result.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(lebron)
    assert summary["pts_avg"] == pytest.approx(lebron["pts"].mean(), abs=0.05)


@pytest.mark.parametrize(
    ("query", "seasons"),
    [
        ("lakers record over the last 12 months", ("2024-25", "2025-26")),
        ("lakers record last 30 days", ("2025-26",)),
    ],
)
def test_lakers_record_over_a_window(query, seasons):
    executed = _execute(query)
    assert executed.route == "team_record"
    assert executed.metadata.get("player") is None
    rows = _window_rows("team_game_stats", executed, seasons)
    lakers = rows[rows["team_abbr"] == "LAL"]
    assert len(lakers)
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
