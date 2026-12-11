"""C1: a team's players as the subject: "who on the lakers scored 30",
"which lakers scored 30", "lakers who scored 30", and "who scored 30 for the
lakers the most times".

These listed the Lakers' own team games (every game with 30+ team points);
"which lakers scored 30 against the celtics" found nothing. They now list the
Lakers players' games, and "the most times" ranks the Lakers players by
30-point games, as "who has the most 30 point games for the lakers" does.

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


def _ok(query: str) -> dict:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.to_dict()


@pytest.mark.parametrize(
    "query",
    [
        "who on the lakers scored 30 2024-25",
        "which lakers scored 30 in 2024-25",
        "lakers who scored 30 in 2024-25",
        "what lakers have scored 30 in 2024-25",
    ],
)
def test_team_players_as_the_subject_list_their_games(query):
    games = _games()
    hits = games[(games.team_abbr == "LAL") & (games.pts >= 30)]
    expected = sorted(zip(hits.player_name, hits.game_id))
    assert expected
    rows = _ok(query)["sections"]["finder"]
    assert sorted((r["player_name"], r["game_id"]) for r in rows) == expected


def test_which_lakers_against_a_team():
    games = _games()
    hits = games[
        (games.team_abbr == "LAL") & (games.opponent_team_abbr == "BOS") & (games.pts >= 30)
    ]
    expected = sorted(zip(hits.player_name, hits.game_id))
    assert expected
    rows = _ok("which lakers scored 30 against the celtics 2024-25")["sections"]["finder"]
    assert sorted((r["player_name"], r["game_id"]) for r in rows) == expected


@pytest.mark.parametrize(
    "query",
    [
        "who scored 30 for the lakers the most times 2024-25",
        "who on the lakers has scored 30 the most in 2024-25",
    ],
)
def test_the_most_times_ranks_the_team_players(query):
    games = _games()
    counts = games[(games.team_abbr == "LAL") & (games.pts >= 30)].groupby("player_name").size()
    assert parse_query(query)["route"] == "player_occurrence_leaders"
    rows = _ok(query)["sections"]["leaderboard"]
    got = {r["player_name"]: int(r["games_pts_30+"]) for r in rows}
    assert got == {name: int(n) for name, n in counts.items()}
    assert rows[0]["player_name"] == counts.idxmax()


def test_league_most_times_is_the_30_point_games_board():
    kwargs = parse_query("who scored 30 the most times this season")["route_kwargs"]
    assert kwargs.get("stat") == "games_30p"
    assert not kwargs.get("unsupported_filters")


@pytest.mark.parametrize(
    "query",
    [
        "which lakers games did they score 130",
        "lakers who won",
        "who scored 40 on the lakers",
        # Review of #811: a word before "games", or a team-sized total.
        "which lakers home games had 130 points",
        "what lakers playoff games had 120 points",
        "which celtics home wins did they score 120",
        "which lakers seasons did they score 120",
        "which lakers scored 130",
        "lakers who scored 130",
    ],
)
def test_team_games_and_opponents_stay_as_they_were(query):
    assert parse_query(query)["route"] != "player_game_finder"
