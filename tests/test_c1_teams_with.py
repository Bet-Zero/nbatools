"""C1: "teams with <game condition>" lists every team with such a game.

"teams with 120 point games" and "teams with a 140 point game" were
unrouted; "teams with 120 points and 15 threes" and "teams with at least 5
120 point games" were refused. Each now lists every team with a qualifying
game (or with at least the stated number), most often first, as "players
with ..." does for players. A bare "teams with 120 points" (a game or an
average) still does not route.

Expected counts come from the raw fixture team game rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/team_game_stats")


def _games() -> pd.DataFrame:
    return pd.concat(
        pd.read_csv(path).assign(season=path.name[:7])
        for path in sorted(_RAW.glob("*_regular_season.csv"))
    )


def _expected(mask, at_least: int = 1) -> list[tuple[str, int]]:
    games = _games()
    counts = games[mask(games)].groupby("team_abbr").size()
    return sorted((team, int(n)) for team, n in counts.items() if n >= at_least)


def _answered(query: str) -> list[tuple[str, int]]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok"
    assert executed.route == "team_occurrence_leaders"
    rows = executed.to_dict()["sections"]["leaderboard"]
    column = next(c for c in rows[0] if c.startswith("games_") and c != "games_played")
    counts = [row[column] for row in rows]
    assert counts == sorted(counts, reverse=True)
    return sorted((row["team_abbr"], int(row[column])) for row in rows)


@pytest.mark.fixture_data
@pytest.mark.parametrize(
    ("query", "mask", "at_least"),
    [
        (
            "teams with 120 point games 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 120),
            1,
        ),
        (
            "teams with a 130 point game 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 130),
            1,
        ),
        (
            "teams with 120 points and 15 threes 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 120) & (g.fg3m >= 15),
            1,
        ),
        (
            "teams with at least 5 120 point games 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 120),
            5,
        ),
        (
            "teams with 120 points 5 or more times at home 2024-25",
            lambda g: (g.season == "2024-25") & (g.pts >= 120) & (g.is_home == True),  # noqa: E712
            5,
        ),
        # The singular "three" (#800).
        (
            "teams with 20 three games 2024-25",
            lambda g: (g.season == "2024-25") & (g.fg3m >= 20),
            1,
        ),
        (
            "teams with 120 point games since 2024",
            lambda g: (g.season >= "2024-25") & (g.pts >= 120),
            1,
        ),
    ],
)
def test_lists_every_team_with_such_games(query, mask, at_least):
    assert _answered(query) == _expected(mask, at_least)


@pytest.mark.parametrize(
    "query",
    [
        # A game or an average: still not read as either.
        "teams with 120 points",
        # Beyond any team's single game.
        "teams with 250 point games",
    ],
)
def test_no_list_without_a_game(query):
    with pytest.raises(ValueError):
        parse_query(query)


def test_players_lists_are_unchanged():
    assert parse_query("players with 30 point games")["route"] == "player_occurrence_leaders"
    assert parse_query("most 120 point games by a team")["route_kwargs"]["limit"] == 10
