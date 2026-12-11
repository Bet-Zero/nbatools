"""C1: "players with <game condition>" with a count of games.

"players with at least 3 30 point games" answered a top-10 board of 30 point
games that cut off players with three to five of them; "players with 3 or
more 30 point games" and "players with 30 points and 10 rebounds in 3 or more
games" were unrouted or refused; "players with 30 points and 10 rebounds
2024-25" (a season with no "in") was refused. Each now lists every player
with at least that many qualifying games, most often first.

Expected counts come from the raw fixture player game rows, not the engine.
Fixture: three regular seasons, 2023-24 to 2025-26.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


def _games() -> pd.DataFrame:
    return pd.concat(
        pd.read_csv(path).assign(season=path.name[:7])
        for path in sorted(_RAW.glob("*_regular_season.csv"))
    )


def _expected(mask, at_least: int) -> list[tuple[str, int]]:
    games = _games()
    counts = games[mask(games)].groupby("player_name").size()
    return sorted((name, int(n)) for name, n in counts.items() if n >= at_least)


def _answered(query: str) -> list[tuple[str, int]]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok"
    assert executed.route == "player_occurrence_leaders"
    rows = executed.to_dict()["sections"]["leaderboard"]
    column = next(
        c
        for c in rows[0]
        if (c.startswith("games_") and c != "games_played") or c.endswith("doubles")
    )
    counts = [row[column] for row in rows]
    assert counts == sorted(counts, reverse=True)
    return sorted((row["player_name"], int(row[column])) for row in rows)


def _pts30(g):
    return (g.season == "2024-25") & (g.pts >= 30)


def _pts30_reb10(g):
    return (g.season == "2024-25") & (g.pts >= 30) & (g.reb >= 10)


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("query", "mask", "at_least"),
    [
        ("players with at least 3 30 point games 2024-25", _pts30, 3),
        ("players with 3 or more 30 point games in 2024-25", _pts30, 3),
        ("players with 3+ 30 point games 2024-25", _pts30, 3),
        ("players with 30 point games in at least 5 games 2024-25", _pts30, 5),
        ("players with 30 point games 5 times or more 2024-25", _pts30, 5),
        ("players with 30 points 3 or more times 2024-25", _pts30, 3),
        ("players with 30 points in at least 3 games 2024-25", _pts30, 3),
        ("players with 30 points and 10 rebounds in 3 or more games 2024-25", _pts30_reb10, 3),
        ("players with 30 points and 10 rebounds at least 2 times 2024-25", _pts30_reb10, 2),
        ("players with 30 points and 10 rebounds 2024-25", _pts30_reb10, 1),
        # The singular "three" (#800).
        (
            "players with 5 three games 2024-25",
            lambda g: (g.season == "2024-25") & (g.fg3m >= 5),
            1,
        ),
        (
            "players with a 5 three pointer game 2024-25",
            lambda g: (g.season == "2024-25") & (g.fg3m >= 5),
            1,
        ),
        (
            "players with 3 three games at least 3 times 2024-25",
            lambda g: (g.season == "2024-25") & (g.fg3m >= 3),
            3,
        ),
        (
            "players with at least 4 30 point games 2023-24 to 2024-25",
            lambda g: g.season.isin(["2023-24", "2024-25"]) & (g.pts >= 30),
            4,
        ),
        (
            "players with 3+ 25 point 10 rebound games since 2024",
            lambda g: (g.season >= "2024-25") & (g.pts >= 25) & (g.reb >= 10),
            3,
        ),
        (
            "players with 5 threes 3 or more times at home 2024-25",
            lambda g: (g.season == "2024-25") & (g.fg3m >= 5) & (g.is_home == 1),
            3,
        ),
    ],
)
def test_lists_every_player_with_that_many_games(query, mask, at_least):
    assert _answered(query) == _expected(mask, at_least)


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("query", "at_least"),
    [
        ("players with a triple double at least 2 times", 2),
        # Was refused on purpose while the count was dropped (#380).
        ("players with 3 or more triple doubles", 3),
    ],
)
def test_triple_double_count_keeps_every_player_with_that_many(query, at_least):
    games = _games()
    td = games[
        (games.season == "2025-26")
        & ((games[["pts", "reb", "ast", "stl", "blk"]] >= 10).sum(axis=1) >= 3)
    ]
    counts = td.groupby("player_name").size()
    expected = sorted((n, int(c)) for n, c in counts.items() if c >= at_least)
    assert _answered(query) == expected


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("query", "mask", "at_least"),
    [
        # Both were refused on purpose while the count or the span was lost
        # (#380); the count now reaches the board, and "two seasons ago" is
        # read as 2023-24 (the fixture's latest season is 2025-26).
        (
            "players with 10 or more 30 point games",
            lambda g: (g.season == "2025-26") & (g.pts >= 30),
            10,
        ),
        (
            "players with 30 point games two seasons ago",
            lambda g: (g.season == "2023-24") & (g.pts >= 30),
            1,
        ),
    ],
)
def test_formerly_refused_wordings_now_answer(query, mask, at_least):
    assert _answered(query) == _expected(mask, at_least)


@pytest.mark.parametrize(
    ("query", "count"),
    [
        ("players with at least 3 30 point games", 3),
        ("players with 30 points and 10 rebounds in 4 or more games", 4),
        ("players with 30 point games 2 times or more", 2),
    ],
)
def test_the_count_reaches_the_board(query, count):
    kwargs = parse_query(query)["route_kwargs"]
    assert kwargs["min_occurrences"] == count
    assert kwargs["limit"] is None


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    "query",
    [
        "players with at least 3 30 point games vs winning teams",
        "players with 30 point games at least 3 times vs winning teams",
        "players with 3 or more 30 point games vs winning teams",
    ],
)
def test_vs_winning_teams_stays_a_player_list(query):
    # "teams" in the opponent group once sent the list to a team board.
    kwargs = parse_query(query)["route_kwargs"]
    assert parse_query(query)["route"] == "player_occurrence_leaders"
    assert kwargs["min_occurrences"] == 3
    assert kwargs["opponent_quality"]["surface_term"] == "winning teams"


@pytest.mark.parametrize(
    "query",
    [
        # No NBA season ended then: the year was dropped and 2025-26 answered.
        "players with 30 point games 2099",
        "players with 30 point games 2040",
        # A year mid-question is not read by the season reader.
        "players with 30 point games 2024 at home",
    ],
)
def test_an_unread_bare_year_is_not_dropped(query):
    with pytest.raises(ValueError):
        parse_query(query)


@pytest.mark.parametrize(
    "query",
    [
        # A bare stat bound may be a season total; it still does not route.
        "players with 30 points",
        # "at least 30 points" is a bound, not a count of games.
        "players with at least 30 points",
        # Two counts of games.
        "players with at least 3 30 point games in at least 5 games",
    ],
)
def test_no_count_is_invented(query):
    try:
        kwargs = parse_query(query)["route_kwargs"]
    except ValueError:
        return
    assert not kwargs.get("min_occurrences")
