"""C1: "who led the Lakers in scoring last game" ranks that game.

The team-players board kept the season (or two) and dropped "last game", so
the answer was the team's season scoring averages. Now the board covers the
team's last N games: every player who played in them, ranked by the stat. "Lakers leading
scorer last 3 games" read each player's own last 3 games, and "Lakers
leading scorer last game" was refused; both now read the team's games.

Expected values come from the raw fixture rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw")
_SEASONS = ("2023-24", "2024-25", "2025-26")


def _player_rows() -> pd.DataFrame:
    return pd.concat(
        [
            pd.read_csv(_RAW / "player_game_stats" / f"{season}_regular_season.csv")
            for season in _SEASONS
        ]
    )


def _expected(team: str, stat: str, games: int, opponent: str | None = None):
    rows = _player_rows()
    rows = rows[rows["team_abbr"] == team]
    if opponent:
        rows = rows[rows["opponent_team_abbr"] == opponent]
    recent = (
        rows[["game_id", "game_date"]]
        .drop_duplicates()
        .sort_values(["game_date", "game_id"], ascending=False)
        .head(games)["game_id"]
    )
    rows = rows[rows["game_id"].isin(recent)]
    means = rows.groupby("player_name")[stat].mean()
    return means.sort_values(ascending=False)


def _leaderboard(query: str) -> list[dict]:
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed.to_dict()["sections"]["leaderboard"]


@pytest.mark.parametrize(
    ("query", "team", "stat", "games"),
    [
        ("who led the lakers in scoring last game", "LAL", "pts", 1),
        ("who had the most rebounds for the celtics last game", "BOS", "reb", 1),
        ("who led the lakers in scoring the last 5 games", "LAL", "pts", 5),
        ("lakers leading scorer last game", "LAL", "pts", 1),
        ("lakers top scorer last game", "LAL", "pts", 1),
        ("who was the lakers leading scorer in their last game", "LAL", "pts", 1),
        ("which laker scored the most points last game", "LAL", "pts", 1),
        # The team's last 3 games, not each player's last 3.
        ("lakers leading scorer last 3 games", "LAL", "pts", 3),
        ("celtics top rebounder last 10 games", "BOS", "reb", 10),
    ],
)
def test_team_last_games_board(query, team, stat, games):
    expected = _expected(team, stat, games)
    rows = _leaderboard(query)
    col = f"{stat}_per_game"
    # Ties share the top value; either may be listed first.
    assert rows[0][col] == pytest.approx(expected.iloc[0])
    assert rows[0]["player_name"] in set(expected[expected == expected.iloc[0]].index)
    assert {r["player_name"] for r in rows} <= set(expected.index)
    assert all(r["team_abbr"] == team for r in rows)


def test_last_meeting_board():
    query = "who scored the most the last time the lakers played the celtics"
    expected = _expected("LAL", "pts", 1, opponent="BOS")
    rows = _leaderboard(query)
    assert rows[0]["player_name"] == expected.index[0]
    assert rows[0]["pts_per_game"] == pytest.approx(expected.iloc[0])
    assert {r["player_name"] for r in rows} <= set(expected.index)


def test_season_board_unchanged():
    # No window: still the season's per-game leaders.
    parsed = parse_query("who led the lakers in scoring this season")
    assert parsed["route"] == "season_leaders"
    assert not parsed["route_kwargs"].get("team_last_n")


@pytest.mark.parametrize(
    ("query", "route"),
    [
        # Player boards keep their players (the team's game list is wrong).
        ("most points by a laker in a game last 10 games", "player_game_finder"),
        ("which laker has the most 30 point games last 10 games", "player_occurrence_leaders"),
    ],
)
def test_other_team_player_boards_keep_players(query, route):
    assert parse_query(query)["route"] == route


def test_league_last_game_stays_unclear():
    # No team: "last game" is the most recent night, which this board can't
    # read, so it is refused rather than mixing each player's last game.
    parsed = parse_query("who scored the most points last game")
    assert "leaderboard_request_unclear" in parsed["route_kwargs"].get("unsupported_filters", [])
