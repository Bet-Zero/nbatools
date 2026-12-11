"""C1: a team's players with a stated count of games, and "who ... for the
<team>".

"who scored 30 for the lakers at least 3 times" and "which lakers had 30
points 3 times" listed the Lakers' own games with 30+ points (every game);
"lakers players with at least 3 30 point games" and "how many lakers players
had 3 30 point games" were refused. "who scored 30 for the lakers" (no count)
also listed team games. Each now reads the team's players: games they played
for that team.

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


def _games() -> pd.DataFrame:
    return pd.read_csv(_RAW / "2024-25_regular_season.csv")


def _expected(team: str, low: int, high: int | None = None) -> list[tuple[str, int]]:
    games = _games()
    counts = games[(games.pts >= 30) & (games.team_abbr == team)].groupby("player_name").size()
    return sorted(
        (name, int(n)) for name, n in counts.items() if n >= low and (high is None or n <= high)
    )


def _board(query: str) -> tuple[list[tuple[str, int]], list[str]]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    assert executed.route == "player_occurrence_leaders"
    payload = executed.to_dict()
    rows = payload["sections"]["leaderboard"]
    return sorted((row["player_name"], int(row["games_pts_30+"])) for row in rows), payload[
        "caveats"
    ]


@pytest.mark.parametrize(
    "query,team,low,high",
    [
        ("who scored 30 for the lakers at least 3 times 2024-25", "LAL", 3, None),
        ("lakers players with at least 3 30 point games 2024-25", "LAL", 3, None),
        ("which lakers had 30 points 3 times 2024-25", "LAL", 3, None),
        ("lakers players with exactly 6 30 point games 2024-25", "LAL", 6, 6),
        ("players on the lakers with 7 30 point games 2024-25", "LAL", 7, None),
        ("who had 30 points for the celtics 5 times 2024-25", "BOS", 5, None),
    ],
)
def test_team_players_list_keeps_the_count(query, team, low, high):
    rows, caveats = _board(query)
    expected = _expected(team, low, high)
    assert expected
    assert rows == expected
    wording = f"exactly {low}" if high == low else f"at least {low}"
    assert f"players with {wording} qualifying games" in caveats


@pytest.mark.parametrize(
    "query,low,high,phrase",
    [
        (
            "how many lakers players had 3 30 point games 2024-25",
            3,
            None,
            "Los Angeles Lakers players have had 3+ games",
        ),
        (
            "how many players on the lakers had exactly 6 30 point games 2024-25",
            6,
            6,
            "1 Los Angeles Lakers player has had exactly 6 games",
        ),
    ],
)
def test_team_players_count(query, low, high, phrase):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok"
    payload = executed.to_dict()
    assert payload["sections"]["count"][0]["count"] == len(_expected("LAL", low, high))
    assert phrase in payload["metadata"]["count_phrase"]


def test_who_for_the_team_lists_its_players_games():
    executed = execute_natural_query("who scored 30 for the lakers 2024-25")
    assert executed.route == "player_game_finder"
    rows = executed.to_dict()["sections"]["finder"]
    games = _games()
    expected = games[(games.pts >= 30) & (games.team_abbr == "LAL")]
    assert len(rows) == len(expected)
    assert {row["player_name"] for row in rows} == set(expected.player_name)


@pytest.mark.parametrize(
    "query",
    [
        "who scored 30 against the lakers 2024-25",
        "who did the lakers beat 2024-25",
        "lakers players with 30 point games 2024-25",
    ],
)
def test_other_team_wordings_keep_their_routes(query):
    parsed = parse_query(query)
    assert parsed["route"] != "player_occurrence_leaders"
    assert "max_occurrences" not in (parsed.get("route_kwargs") or {})


@pytest.mark.parametrize(
    "query",
    [
        "who dropped 40 on the lakers 2024-25",
        "who scored 40 on the lakers 2024-25",
        "who scored 30 on the lakers 3 times 2024-25",
    ],
)
def test_on_the_team_is_not_its_own_players(query):
    # "on the Lakers" is against them; it must not list Lakers players.
    parsed = parse_query(query)
    assert parsed.get("route_kwargs", {}).get("team") != "LAL" or parsed["route"] not in (
        "player_occurrence_leaders",
        "player_game_finder",
    )
