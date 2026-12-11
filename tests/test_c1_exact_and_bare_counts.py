"""C1: an exact or bare count of games on a "players with" / "who had" list.

"which player had 30 points 3 times" answered every 30 point game (the count
was dropped); "players with 3 30 point games" was unrouted; "players with
exactly 4 30 point games" had no reading, and "who had 30 points exactly 3
times" was read as games with exactly 3 points. A bare count now reads as at
least that many and "exactly N" as that many; the answer says which.

Expected counts come from the raw fixture player and team game rows, not the
engine. Fixture: three regular seasons, 2023-24 to 2025-26.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_ROOT = Path("qa/fixtures/query_engine_sample/data/raw")


def _games(kind: str) -> pd.DataFrame:
    return pd.read_csv(_ROOT / kind / "2024-25_regular_season.csv")


def _expected(kind: str, mask, key: str, low: int, high: int | None) -> list[tuple[str, int]]:
    games = _games(kind)
    counts = games[mask(games)].groupby(key).size()
    return sorted(
        (name, int(n)) for name, n in counts.items() if n >= low and (high is None or n <= high)
    )


def _answered(query: str, route: str = "player_occurrence_leaders") -> tuple[list, list]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    assert executed.route == route
    payload = executed.to_dict()
    rows = payload["sections"]["leaderboard"]
    column = next(
        c
        for c in rows[0]
        if (c.startswith("games_") and c != "games_played") or c.endswith("doubles")
    )
    name = "player_name" if "player_name" in rows[0] else "team_abbr"
    return sorted((row[name], int(row[column])) for row in rows), payload["caveats"]


def _pts30(g):
    return g.pts >= 30


def _triple_double(g):
    return (g[["pts", "reb", "ast", "stl", "blk"]] >= 10).sum(axis=1) >= 3


@pytest.mark.parametrize(
    "query,mask,low,high",
    [
        ("which player had 30 points 4 times 2024-25", _pts30, 4, None),
        ("who had 30 points 4 times 2024-25", _pts30, 4, None),
        ("players with 4 30 point games 2024-25", _pts30, 4, None),
        ("players with exactly 4 30 point games 2024-25", _pts30, 4, 4),
        ("who had 30 points exactly 4 times 2024-25", _pts30, 4, 4),
        ("players with 30 point games in exactly 6 games 2024-25", _pts30, 6, 6),
        ("players with 3 triple doubles 2024-25", _triple_double, 3, None),
        ("players with exactly 4 triple doubles 2024-25", _triple_double, 4, 4),
        ("who had a triple double exactly 5 times 2024-25", _triple_double, 5, 5),
    ],
)
def test_player_list_keeps_the_count(query, mask, low, high):
    rows, caveats = _answered(query)
    expected = _expected("player_game_stats", mask, "player_name", low, high)
    assert expected
    assert rows == expected
    wording = f"exactly {low}" if high == low else f"at least {low}"
    assert f"players with {wording} qualifying games" in caveats


def test_team_list_keeps_an_exact_count():
    rows, caveats = _answered(
        "teams with exactly 2 130 point games 2024-25", route="team_occurrence_leaders"
    )
    expected = _expected("team_game_stats", lambda g: g.pts >= 130, "team_abbr", 2, 2)
    assert expected
    assert rows == expected
    assert "teams with exactly 2 qualifying games" in caveats


def test_no_player_with_exactly_that_many_is_no_match():
    # Two players have 2 and two have 4; none has exactly 3.
    assert not _expected("player_game_stats", _pts30, "player_name", 3, 3)
    for query in (
        "players with exactly 3 30 point games 2024-25",
        "who had 30 points exactly 3 times 2024-25",
    ):
        executed = execute_natural_query(query)
        assert executed.route == "player_occurrence_leaders"
        assert executed.result_status == "no_result"
        assert executed.result_reason == "no_match"


def test_exact_count_is_not_a_stat_value():
    parsed = parse_query("who had 30 points exactly 3 times 2024-25")
    kwargs = parsed["route_kwargs"]
    assert kwargs["stat"] == "pts"
    assert kwargs["min_value"] == 30
    assert kwargs.get("max_value") is None
    assert kwargs["min_occurrences"] == 3
    assert kwargs["max_occurrences"] == 3


def test_an_exact_stat_value_still_reads():
    kwargs = parse_query("lebron points exactly 30")["route_kwargs"]
    assert kwargs["min_value"] == 30
    assert kwargs["max_value"] == 30


def test_uncounted_list_has_no_count_caveat():
    rows, caveats = _answered("players with 30 point games 2024-25")
    assert rows == _expected("player_game_stats", _pts30, "player_name", 1, None)
    assert not any("qualifying games" in c for c in caveats)


@pytest.mark.parametrize(
    "query",
    [
        "players with 30 points 0 times 2024-25",
        "players with 0 30 point games 2024-25",
        "players with exactly 0 30 point games 2024-25",
    ],
)
def test_a_zero_count_is_not_read_as_a_list(query):
    # The board lists players with at least one such game; "0 times" asks for
    # the others, so it must not answer with the players who did it.
    try:
        parsed = parse_query(query)
    except ValueError:
        return
    assert parsed["route"] != "player_occurrence_leaders"


def _lebron(season: str) -> pd.DataFrame:
    games = pd.read_csv(_ROOT / "player_game_stats" / f"{season}_regular_season.csv")
    return games[games.player_name == "LeBron James"]


@pytest.mark.parametrize(
    "query,stat,value",
    [
        ("lebron assists = 10 games", "ast", 10),
        ("lebron points = 30 times", "pts", 30),
        ("lebron points exactly 30 games", "pts", 30),
    ],
)
def test_an_equals_sign_before_games_stays_an_equality(query, stat, value):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok"
    rows = executed.to_dict()["sections"]["finder"]
    games = _lebron("2025-26")
    expected = int((games[stat] == value).sum())
    assert expected
    assert len(rows) == expected
    assert all(row[stat] == value for row in rows)
