""" "LeBron's first 3 30 point games" are his earliest three (2026-12-09).

They were ranked by points. Like "first 30 point game", the earliest games
are searched in every season unless one is named. Expected games come from
the fixture with pandas.
"""

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_SEASONS = ("2023-24", "2024-25", "2025-26")


def _earliest(name_col: str, name: str, stat: str, floor: float, n: int, kind: str):
    frames = [data_read_csv(f"raw/{kind}/{s}_regular_season.csv") for s in _SEASONS]
    games = pd.concat(frames)
    games = games[(games[name_col] == name) & (games[stat] >= floor)]
    return [str(d)[:10] for d in games.sort_values("game_date")["game_date"].head(n)]


def _dates(query: str) -> list[str]:
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason)
    return [str(r["game_date"])[:10] for r in result.result.to_dict()["sections"]["finder"]]


@pytest.mark.parametrize(
    "query",
    [
        "lebron first 3 30 point games",
        "first 3 30 point games for lebron",
        "lebron earliest 3 30 point games",
        "lebron first three 30 point games",
    ],
)
def test_first_three_are_the_earliest_three(query):
    expected = _earliest("player_name", "LeBron James", "pts", 30, 3, "player_game_stats")
    assert len(expected) == 3
    assert _dates(query) == expected


def test_team_first_five():
    expected = _earliest("team_abbr", "LAL", "pts", 120, 5, "team_game_stats")
    assert len(expected) == 5
    assert _dates("lakers first 5 120 point games") == expected


@pytest.mark.parametrize(
    "query,limit,sort_by",
    [
        ("lebron first 30 point game", 1, "game_date"),
        ("lebron first 2 30 point 10 rebound games", 2, "game_date"),
        # A ranking word keeps the ranking.
        ("lebron top 3 30 point games", 3, "stat"),
    ],
)
def test_reading(query, limit, sort_by):
    kwargs = parse_query(query)["route_kwargs"]
    assert (kwargs["limit"], kwargs["sort_by"]) == (limit, sort_by)


def test_of_the_season_keeps_the_season():
    kwargs = parse_query("lebron first 3 30 point games of the season")["route_kwargs"]
    assert kwargs["season"] == "2025-26" and kwargs["sort_by"] == "game_date"


def test_first_zero_is_not_a_count():
    assert parse_query("lebron first 0 30 point games")["route_kwargs"]["limit"] != 0
