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
    "anchor,start",
    [("2026-12-08", "2026-12-01"), ("2026-03-31", "2026-03-01"), ("2026-02-01", "2026-02-01")],
)
def test_window_is_month_to_date(anchor, start):
    window = extract_date_range("lebron games this month", None, anchor_date=pd.Timestamp(anchor))
    assert window == (start, anchor)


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
