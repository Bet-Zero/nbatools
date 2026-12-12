"""A month named without a year or season is its most recent one, and a month
still under way ends at the last loaded day.

On 2026-12-12 (season 2026-27) "Pistons record since January" read January 2027,
a future month, and was refused; "LeBron stats in December" ran to December 31,
past the loaded data, and was refused too.
"""

from datetime import date

import pandas as pd
import pytest

from nbatools.commands._date_utils import extract_date_range
from nbatools.commands._seasons import request_calendar
from nbatools.commands.natural_query import parse_query

pytestmark = pytest.mark.parser

TODAY = date(2026, 12, 12)


@pytest.fixture(autouse=True)
def _season_2026_27(monkeypatch):
    # The live default: the season under way, with games loaded through
    # early December.
    from nbatools.commands import natural_query

    monkeypatch.setattr(natural_query, "default_season_for_context", lambda *_a, **_k: "2026-27")
    monkeypatch.setattr(natural_query, "compute_current_through", lambda *_a, **_k: "2026-12-04")


def _kwargs(query: str) -> dict:
    with request_calendar(TODAY):
        return parse_query(query)["route_kwargs"]


def test_since_a_month_ahead_of_today_is_this_past_one():
    kw = _kwargs("pistons record since january")
    assert kw["start_date"] == "2026-01-01"
    assert (kw.get("start_season"), kw.get("end_season")) == ("2025-26", "2026-27")


def test_in_a_month_ahead_of_today_is_this_past_one():
    kw = _kwargs("lebron stats in january")
    assert (kw["start_date"], kw["end_date"]) == ("2026-01-01", "2026-01-31")
    assert kw["season"] == "2025-26"


def test_in_this_month_ends_at_the_last_loaded_day():
    kw = _kwargs("lebron stats in december")
    assert (kw["start_date"], kw["end_date"]) == ("2026-12-01", "2026-12-04")
    assert kw["season"] == "2026-27"


def test_a_month_under_way_ends_at_the_last_loaded_day():
    with request_calendar(TODAY):
        window = extract_date_range(
            "lebron stats in december", "2026-27", anchor_date=pd.Timestamp("2026-12-04")
        )
    assert window == ("2026-12-01", "2026-12-04")


@pytest.mark.parametrize(
    "query,start,end",
    [
        # A year or season named keeps its own month.
        ("lebron stats in december 2024", "2024-12-01", "2024-12-31"),
        ("lebron stats in january this season", "2027-01-01", "2027-01-31"),
        # A past month of this season is unchanged.
        ("lebron stats in november", "2026-11-01", "2026-11-30"),
    ],
)
def test_named_years_and_past_months_are_unchanged(query, start, end):
    kw = _kwargs(query)
    assert (kw["start_date"], kw["end_date"]) == (start, end)
