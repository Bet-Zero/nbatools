""" "this month" is a date window, the 1st of the month through today (2026-12-08).

It was not read at all, so "LeBron games with 20 points this month" searched
the season (and could widen to every season).
"""

from datetime import date

import pandas as pd
import pytest

from nbatools.commands._date_utils import extract_date_range
from nbatools.commands._seasons import request_calendar
from nbatools.commands.natural_query import parse_query

pytestmark = pytest.mark.parser


@pytest.mark.parametrize(
    "today,start",
    [("2026-12-08", "2026-12-01"), ("2026-03-31", "2026-03-01"), ("2026-02-01", "2026-02-01")],
)
def test_window_is_month_to_date(today, start):
    with request_calendar(date.fromisoformat(today)):
        window = extract_date_range("lebron games this month", None)
    assert window == (start, today)


def test_window_ends_at_the_last_loaded_day_this_month():
    # Dec 8 with data through Dec 4: Dec 1 to Dec 4, the games there are.
    with request_calendar(date(2026, 12, 8)):
        window = extract_date_range(
            "lebron games this month", None, anchor_date=pd.Timestamp("2026-12-04")
        )
    assert window == ("2026-12-01", "2026-12-04")


def test_stale_data_does_not_move_the_month():
    # On Dec 1 with data through Nov 30, "this month" is December (no games
    # yet), never November.
    with request_calendar(date(2026, 12, 1)):
        window = extract_date_range(
            "lebron games this month", None, anchor_date=pd.Timestamp("2026-11-30")
        )
    assert window == ("2026-12-01", "2026-12-01")


@pytest.mark.parametrize(
    "query",
    [
        "lebron points this month last season",
        "lebron points this month in 2024-25",
        "lebron points this month last year",
        "lebron this month vs last month",
        "lebron points this month in march",
    ],
)
def test_this_month_with_another_time_refuses(query):
    with request_calendar(date(2026, 12, 8)):
        parsed = parse_query(query)
    assert "date_window" in parsed["route_kwargs"]["unsupported_filters"]


def test_this_month_this_season_is_one_window():
    with request_calendar(date(2026, 12, 8)):
        parsed = parse_query("lebron points this season this month")
    assert not parsed["route_kwargs"].get("unsupported_filters")
    assert parsed["route_kwargs"]["start_date"] == "2026-12-01"


@pytest.mark.parametrize(
    "query,route",
    [
        ("lebron games with 20 points this month", "player_game_finder"),
        ("lebron triple doubles this month", "player_game_finder"),
        ("lakers losses this month", "game_finder"),
        ("lakers record this month", "team_record"),
        ("who has scored the most points this month", "season_leaders"),
        ("lebron averages this month", "player_game_summary"),
    ],
)
def test_this_month_reaches_the_route(query, route):
    with request_calendar(date(2026, 12, 8)):
        parsed = parse_query(query)
    assert parsed["route"] == route
    kwargs = parsed["route_kwargs"]
    assert (kwargs["start_date"], kwargs["end_date"]) == ("2026-12-01", "2026-12-08")
    # A window named, so no widening to every season.
    assert not parsed.get("all_seasons_fallback")


def test_by_month_is_still_a_split():
    with request_calendar(date(2026, 12, 8)):
        parsed = parse_query("lebron points by month")
    assert parsed["route"] == "player_split_summary"
    assert not parsed["route_kwargs"].get("start_date")


@pytest.mark.fixture_data
def test_lakers_record_this_month_matches_the_fixture():
    from nbatools.data_source import data_read_csv
    from nbatools.query_service import execute_natural_query

    frame = data_read_csv("raw/team_game_stats/2025-26_regular_season.csv")
    dates = pd.to_datetime(frame["game_date"])
    rows = frame[(frame["team_abbr"] == "LAL") & (dates >= "2026-03-01") & (dates <= "2026-03-20")]
    assert len(rows)
    with request_calendar(date(2026, 3, 20)):
        result = execute_natural_query("lakers record this month")
    (summary,) = result.result.to_dict()["sections"]["summary"]
    assert (summary["wins"], summary["losses"]) == (
        int((rows["wl"] == "W").sum()),
        int((rows["wl"] == "L").sum()),
    )


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    "query", ["lakers record this month in 2025-26", "lakers record this month in 2026"]
)
def test_naming_the_current_season_is_the_same_window(query):
    # The fixture's current season is 2025-26.
    with request_calendar(date(2026, 3, 20)):
        parsed = parse_query(query)
    assert not parsed["route_kwargs"].get("unsupported_filters")
    assert parsed["route_kwargs"]["start_date"] == "2026-03-01"
