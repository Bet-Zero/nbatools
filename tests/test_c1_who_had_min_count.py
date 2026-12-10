"""C1: "who had <game condition> at least N times" lists players.

"who had 30 points and 10 rebounds at least 3 times", "who had 3 or more 30
point games" and "which players had 30 point games at least 3 times" answered
a game list and dropped the count. With a stated count they now answer as
"players with ...": every player with at least that many qualifying games.
An uncounted "who had a 30 point game" keeps its game list.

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
    return sorted((row["player_name"], int(row[column])) for row in rows)


def _td(g):
    return (g[["pts", "reb", "ast", "stl", "blk"]] >= 10).sum(axis=1) >= 3


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("query", "mask", "at_least"),
    [
        (
            "who had 30 points and 10 rebounds at least 3 times 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30) & (g.reb >= 10),
            3,
        ),
        (
            "who had 3 or more 30 point games 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30),
            3,
        ),
        (
            "who had 30 points 3 or more times 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30),
            3,
        ),
        (
            "which players had 30 point games at least 3 times",
            lambda g: (g.season == "2025-26") & (g.pts >= 30),
            3,
        ),
        # "scored" with a bare number reads points (#794).
        (
            "who scored 30 in at least 3 games 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30),
            3,
        ),
        (
            "who scored 30 or more at least 3 times 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30),
            3,
        ),
        (
            "who scored 30 points in at least 3 games 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30),
            3,
        ),
        (
            "who scored 30+ in 5 or more games",
            lambda g: (g.season == "2025-26") & (g.pts >= 30),
            5,
        ),
        (
            "who has scored 40 at least 2 times",
            lambda g: (g.season == "2025-26") & (g.pts >= 40),
            2,
        ),
        (
            "who scored 30 at least 3 times at home 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30) & (g.is_home == 1),
            3,
        ),
        (
            "players with 30 or more points 3 or more times 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 30),
            3,
        ),
        (
            "who has 3 or more triple doubles",
            lambda g: (g.season == "2025-26") & _td(g),
            3,
        ),
        (
            "who had a triple double at least 3 times",
            lambda g: (g.season == "2025-26") & _td(g),
            3,
        ),
    ],
)
def test_counted_who_had_lists_every_player_with_that_many(query, mask, at_least):
    assert _answered(query) == _expected(mask, at_least)


@pytest.mark.parametrize(
    ("query", "route"),
    [
        # Uncounted: a list of the games themselves, as before.
        ("who had 30 point games 2024-25", "player_game_finder"),
        ("who had a triple double", "player_game_finder"),
        # A ranking or a bound, not a count of games.
        ("who has the most 30 point games", "season_leaders"),
        ("who had at least 30 points", "season_leaders"),
        ("who scored 30", "top_player_games"),
        ("who scored 30 in 3 straight games", "player_streak_finder"),
        ("who has scored the most", "season_leaders"),
    ],
)
def test_uncounted_wordings_keep_their_routes(query, route):
    parsed = parse_query(query)
    assert parsed["route"] == route
    assert not parsed["route_kwargs"].get("min_occurrences")
