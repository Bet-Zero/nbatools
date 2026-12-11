"""C1: "how many players / teams" with a stated count of games.

"how many players had 4 30 point games" and "had exactly 4 ..." counted every
player with one 30 point game (the count was dropped); "how many players had
at least 4 30 point games" was refused; "how many players had exactly 1
triple double" counted every player with one or more. Each now counts the
"players with" / "teams with" list with that count, and the answer says "4+"
or "exactly 4".

Expected counts come from the raw fixture game rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_ROOT = Path("qa/fixtures/query_engine_sample/data/raw")


def _expected(kind: str, mask, key: str, low: int, high: int | None) -> int:
    games = pd.read_csv(_ROOT / kind / "2024-25_regular_season.csv")
    counts = games[mask(games)].groupby(key).size()
    return int(((counts >= low) & (counts <= (high if high is not None else 10**6))).sum())


def _pts30(g):
    return g.pts >= 30


def _triple_double(g):
    return (g[["pts", "reb", "ast", "stl", "blk"]] >= 10).sum(axis=1) >= 3


def _counted(query: str) -> tuple[int, str]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    payload = executed.to_dict()
    return int(payload["sections"]["count"][0]["count"]), payload["metadata"]["count_phrase"]


@pytest.mark.parametrize(
    "query,mask,low,high,phrase",
    [
        ("how many players had 4 30 point games 2024-25", _pts30, 4, None, "4+ games"),
        ("how many players had at least 4 30 point games 2024-25", _pts30, 4, None, "4+ games"),
        ("how many players had 30 points 4 times 2024-25", _pts30, 4, None, "4+ games"),
        (
            "how many players had exactly 4 30 point games 2024-25",
            _pts30,
            4,
            4,
            "exactly 4 games",
        ),
        (
            "how many players scored 30 in exactly 6 games 2024-25",
            _pts30,
            6,
            6,
            "exactly 6 games",
        ),
        (
            "how many players have had exactly 4 triple doubles 2024-25",
            _triple_double,
            4,
            4,
            "exactly 4 triple-doubles",
        ),
        (
            "how many players had exactly 1 triple double 2024-25",
            _triple_double,
            1,
            1,
            "exactly 1 triple-double",
        ),
        (
            "how many players had exactly 3 30 point games 2024-25",
            _pts30,
            3,
            3,
            "exactly 3 games",
        ),
    ],
)
def test_player_count_keeps_the_count_of_games(query, mask, low, high, phrase):
    count, sentence = _counted(query)
    assert count == _expected("player_game_stats", mask, "player_name", low, high)
    assert phrase in sentence


@pytest.mark.parametrize(
    "query,low,high,phrase",
    [
        ("how many teams had 2 130 point games 2024-25", 2, None, "2+ games"),
        ("how many teams had exactly 2 130 point games 2024-25", 2, 2, "exactly 2 games"),
    ],
)
def test_team_count_keeps_the_count_of_games(query, low, high, phrase):
    count, sentence = _counted(query)
    expected = _expected("team_game_stats", lambda g: g.pts >= 130, "team_abbr", low, high)
    assert expected
    assert count == expected
    assert phrase in sentence


def test_some_counts_are_nonzero():
    # Guard against a fixture where every expected count above is zero.
    assert _expected("player_game_stats", _pts30, "player_name", 4, 4) == 2
    assert _expected("player_game_stats", _triple_double, "player_name", 4, 4) == 5


def test_uncounted_question_keeps_its_route():
    parsed = parse_query("how many players had a 40 point game 2024-25")
    assert parsed["route"] == "player_occurrence_leaders"
    assert not parsed.get("max_occurrences")
    assert not parsed["route_kwargs"].get("min_occurrences")


def test_list_with_singular_double_after_exact_one():
    executed = execute_natural_query("players with exactly 1 triple double 2024-25")
    assert executed.route == "player_occurrence_leaders"
    assert executed.result_reason == "no_match"
