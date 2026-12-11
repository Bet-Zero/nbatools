"""C1: time-span wordings.

- "lebron points per game over the last year", "lakers record over the last
  12 months": a rolling 365-day window. These read as the current season
  only, and even "last 365 days" kept only the current season's games when
  the window crossed into the season before.
- "lebron stats a year ago today": that calendar date, one year back. This
  looked up today.
- "lakers record since last season ended": this season. This summed last
  season and this one.
- "compare lebron to curry", "compare lebron 2023-24 to last season": both
  sides compared. These answered for LeBron alone, and summed every season
  from 2023-24 on into one line.

The fixture clock is 2026-04-12, so the last 365 days run from 2025-04-13 and
take in the end of 2024-25. Expected values come from the raw fixture rows,
not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw")
_WINDOW = ("2025-04-13", "2026-04-12")


def _rows(kind: str, seasons: tuple[str, ...]) -> pd.DataFrame:
    return pd.concat(
        [pd.read_csv(_RAW / kind / f"{season}_regular_season.csv") for season in seasons]
    )


def _in_window(rows: pd.DataFrame) -> pd.DataFrame:
    return rows[(rows["game_date"] >= _WINDOW[0]) & (rows["game_date"] <= _WINDOW[1])]


def _ok(query: str):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed


@pytest.mark.parametrize(
    "query",
    [
        "lebron points per game over the last year",
        "lebron averages over the past year",
        "lebron ppg in the last 12 months",
        "lebron averages last 365 days",
    ],
)
def test_last_year_is_a_rolling_window_across_seasons(query: str) -> None:
    rows = _in_window(_rows("player_game_stats", ("2024-25", "2025-26")))
    lebron = rows[rows["player_name"] == "LeBron James"]
    assert set(lebron["season"]) == {"2024-25", "2025-26"}

    executed = _ok(query)
    assert executed.route == "player_game_summary"
    assert (executed.metadata["start_date"], executed.metadata["end_date"]) == _WINDOW
    summary = executed.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(lebron)
    assert summary["pts_avg"] == pytest.approx(lebron["pts"].mean(), abs=0.05)


def test_team_record_over_the_last_12_months() -> None:
    rows = _in_window(_rows("team_game_stats", ("2024-25", "2025-26")))
    lakers = rows[rows["team_abbr"] == "LAL"]

    executed = _ok("lakers record over the last 12 months")
    assert executed.route == "team_record"
    summary = executed.to_dict()["sections"]["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((lakers["wl"] == "W").sum()),
        int((lakers["wl"] == "L").sum()),
    )


def test_bare_last_year_is_still_last_season() -> None:
    parsed = parse_query("lebron last year")
    assert parsed["route_kwargs"]["season"] == "2024-25"
    assert parsed["route_kwargs"].get("start_date") is None


def test_a_year_ago_today_is_that_date() -> None:
    rows = _rows("player_game_stats", ("2024-25",))
    game = rows[(rows["player_name"] == "Jimmy Butler") & (rows["game_date"] == "2025-04-12")]
    assert len(game) == 1

    for query in ("jimmy butler stats a year ago today", "jimmy butler on this day last year"):
        executed = _ok(query)
        assert executed.metadata["start_date"] == executed.metadata["end_date"] == "2025-04-12"
        finder = executed.to_dict()["sections"]["finder"]
        assert [int(row["pts"]) for row in finder] == [int(game["pts"].iloc[0])]


@pytest.mark.parametrize(
    "query",
    ["lakers record since last season ended", "lakers record since the end of last season"],
)
def test_since_last_season_ended_is_this_season(query: str) -> None:
    lakers = _rows("team_game_stats", ("2025-26",))
    lakers = lakers[lakers["team_abbr"] == "LAL"]

    executed = _ok(query)
    assert executed.metadata["season"] == "2025-26"
    assert executed.metadata.get("start_season") is None
    summary = executed.to_dict()["sections"]["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((lakers["wl"] == "W").sum()),
        int((lakers["wl"] == "L").sum()),
    )


@pytest.mark.parametrize(
    "query",
    ["compare lebron to curry", "compare lebron james with stephen curry in 2024-25"],
)
def test_compare_player_to_player(query: str) -> None:
    executed = _ok(query)
    assert executed.route == "player_compare"
    names = [row["player_name"] for row in executed.to_dict()["sections"]["summary"]]
    assert names == ["LeBron James", "Stephen Curry"]


def test_compare_season_to_season_keeps_seasons_apart() -> None:
    rows = _rows("player_game_stats", ("2023-24", "2024-25", "2025-26"))
    lebron = rows[rows["player_name"] == "LeBron James"]
    expected = [int((lebron["season"] == season).sum()) for season in ("2023-24", "2025-26")]

    executed = _ok("compare lebron 2023-24 to 2025-26")
    assert executed.route == "player_split_summary"
    split = executed.to_dict()["sections"]["split_comparison"]
    assert [int(row["games"]) for row in split] == expected


def test_compare_team_to_team_unchanged() -> None:
    assert parse_query("compare the lakers to the celtics")["route"] == "team_compare"


@pytest.mark.parametrize(
    "query",
    ["compare lakers and celtics head to head", "compare lebron and curry head to head"],
)
def test_compare_head_to_head_keeps_the_filter(query: str) -> None:
    assert parse_query(query)["route_kwargs"]["head_to_head"] is True


def test_compare_from_month_to_month_is_a_span() -> None:
    kwargs = parse_query("compare lebron from january to march")["route_kwargs"]
    assert (kwargs["start_date"], kwargs["end_date"]) == ("2026-01-01", "2026-03-31")
    assert not kwargs.get("unsupported_filters")


@pytest.mark.parametrize("unit", ["days", "weeks", "months", "years"])
def test_a_time_unit_is_not_a_surname(unit: str) -> None:
    from nbatools.commands.entity_resolution import _player_reference_candidate_words

    # "Days" is a real surname (Darius Days); a time unit is never read as one.
    assert unit not in _player_reference_candidate_words(f"lakers record last 3 {unit}")
