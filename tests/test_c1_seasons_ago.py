""" "2 years ago", "three seasons ago", "last year" name a season (2026-12-08).

The words were ignored, so "Lakers record 2 years ago" and "Lakers record
last year" answered for the current season. They count back from the current season, as "last season"
does (one season ago). "since 2 years ago" runs through the current season.

The fixture's current season is 2025-26. Expected records are counted with
pandas from the fixture.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query,season",
    [
        ("lakers record 2 years ago", "2023-24"),
        ("lakers record two years ago", "2023-24"),
        ("lebron stats 2 seasons ago", "2023-24"),
        ("lebron stats from two seasons ago", "2023-24"),
        ("lebron points a year ago", "2024-25"),
        ("lebron games with 30 points 1 season ago", "2024-25"),
        # "last year" is the season before this one, as titles already read it.
        ("lakers record last year", "2024-25"),
        ("lebron 30 point games last year", "2024-25"),
    ],
)
def test_seasons_ago_name_one_season(query, season):
    parsed = parse_query(query)
    assert parsed["season"] == season
    assert parsed["route_kwargs"].get("season") == season


def test_since_seasons_ago_runs_to_now():
    parsed = parse_query("lakers record since 2 years ago")
    assert parsed["route_kwargs"].get("start_season") == "2023-24"
    assert parsed["route_kwargs"].get("end_season") == "2025-26"


def test_last_season_is_unchanged():
    assert parse_query("lakers record last season")["season"] == "2024-25"


def test_record_two_years_ago_is_2023_24():
    games = data_read_csv("raw/team_game_stats/2023-24_regular_season.csv")
    lakers = games[games["team_abbr"] == "LAL"]
    result = execute_natural_query("lakers record 2 years ago")
    assert result.result_status == "ok"
    summary = result.result.to_dict()["sections"]["summary"][0]
    assert (summary["wins"], summary["losses"]) == (
        int((lakers["wl"] == "W").sum()),
        int((lakers["wl"] == "L").sum()),
    )


def test_a_count_of_years_that_is_not_ago_is_unchanged():
    # "in the last 2 years" is a span word the parser already reads.
    kwargs = parse_query("lakers record over the last 2 years")["route_kwargs"]
    assert (kwargs.get("start_season"), kwargs.get("end_season")) == ("2024-25", "2025-26")
