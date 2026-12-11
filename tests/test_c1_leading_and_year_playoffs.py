"""C1: "who's leading the league in assists", "the leading scorer" and
"who scored the most points in the 2023 playoffs".

"who's / who is leading the league in X" was unrouted ("who leads" worked),
"the leading scorer" too; "most points in the 2023 playoffs" refused because
the year written before "playoffs" was left as unexplained wording on the
leaderboard. Each now reads as the board it names.

Expected values come from the raw fixture player game rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


def _kwargs(query: str) -> dict:
    parsed = parse_query(query)
    assert parsed["route"] == "season_leaders", parsed["route"]
    return parsed["route_kwargs"]


@pytest.mark.parametrize(
    "query,stat",
    [
        ("who's leading the league in assists", "ast"),
        ("whos leading the league in assists", "ast"),
        ("who is leading the nba in rebounds", "reb"),
        ("who is currently leading the league in steals", "stl"),
        ("who is leading in assists", "ast"),
        ("who is the leading scorer", "pts"),
        ("who's the leading rebounder", "reb"),
    ],
)
def test_leading_reads_as_the_league_board(query, stat):
    kwargs = _kwargs(query)
    assert kwargs.get("stat") == stat
    assert not kwargs.get("unsupported_filters")


def test_leading_keeps_a_past_season():
    kwargs = _kwargs("who was leading the league in assists in 2019")
    assert (kwargs.get("stat"), kwargs.get("season")) == ("ast", "2018-19")


def test_leading_by_a_margin_is_not_a_board():
    assert parse_query("lakers leading by 10 games")["route"] != "season_leaders"


@pytest.mark.parametrize(
    "query,stat,season,season_type",
    [
        ("who scored the most points in the 2023 playoffs", "pts", "2022-23", "Playoffs"),
        ("most assists in the 2016 playoffs", "ast", "2015-16", "Playoffs"),
        ("rebounding leaders in the 2019 season", "reb", "2018-19", "Regular Season"),
    ],
)
def test_year_before_the_season_word_is_the_season(query, stat, season, season_type):
    kwargs = _kwargs(query)
    assert (kwargs.get("stat"), kwargs.get("season"), kwargs.get("season_type")) == (
        stat,
        season,
        season_type,
    )
    assert not kwargs.get("unsupported_filters")


@pytest.mark.parametrize(
    "query",
    [
        "most points in the 2026 season and playoffs",
        "most points in the 2026 regular season and playoffs",
        "who scored the most points in the 2026 season and postseason",
    ],
)
def test_season_and_playoffs_together_still_refuse(query):
    # The board reads one part only; the review found it answered playoffs.
    assert _kwargs(query).get("unsupported_filters")


def test_a_year_written_twice_still_refuses():
    kwargs = _kwargs("most points in 2023 playoffs vs 2024 playoffs")
    assert kwargs.get("unsupported_filters")


def test_most_points_in_the_2026_playoffs_is_the_points_board():
    # The points board ranks points per game (query_guide: existing per-game
    # semantics); the year before "playoffs" only names the season.
    games = pd.read_csv(_RAW / "2025-26_playoffs.csv")
    per_game = games.groupby("player_name")["pts"].mean().sort_values(ascending=False)
    executed = execute_natural_query("who scored the most points in the 2026 playoffs")
    assert executed.result_status == "ok", executed.result_reason
    top = executed.to_dict()["sections"]["leaderboard"][0]
    assert top["player_name"] == per_game.index[0]
    assert top["pts_per_game"] == pytest.approx(per_game.iloc[0])
