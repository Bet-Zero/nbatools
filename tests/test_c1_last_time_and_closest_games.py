"""C1: "the last time anyone did it" and league-wide close games.

- "last time a player scored 40 against the lakers", "who was the last
  player to score 40", "last 40 point game", "last time anyone had 20
  rebounds": the most recent qualifying game by anyone, from every season
  served. These were refused, or ranked one season's games by points.
- "closest games this season", "tightest games of the year": every close game
  once, smallest winning margin first, as "closest wins" reads. These were
  refused. "lakers closest games" keeps its own reading.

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


def _rows(kind: str) -> pd.DataFrame:
    return pd.concat(
        [pd.read_csv(_RAW / kind / f"{season}_regular_season.csv") for season in _SEASONS]
    )


def _latest_game(rows: pd.DataFrame, stat: str) -> list[tuple[str, str, int]]:
    """Every row of the latest qualifying game, best first."""
    last = rows.sort_values(["game_date", "game_id"]).iloc[-1]["game_id"]
    game = rows[rows["game_id"] == last].sort_values([stat, "player_name"], ascending=[False, True])
    return [(r.player_name, r.game_date, int(getattr(r, stat))) for r in game.itertuples()]


def _ok(query: str):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed


@pytest.mark.parametrize(
    ("query", "stat", "bar", "opponent"),
    [
        ("last time a player scored 40 against the lakers", "pts", 40, "LAL"),
        ("when was the last time someone scored 40 against the lakers?", "pts", 40, "LAL"),
        ("who was the last player to score 40 against the lakers", "pts", 40, "LAL"),
        ("last time anyone scored 35 against the celtics", "pts", 35, "BOS"),
        ("who was the last player to score 40", "pts", 40, None),
        ("last 40 point game", "pts", 40, None),
        ("last time anyone had 20 rebounds", "reb", 20, None),
    ],
)
def test_last_time_anyone_did_it(query, stat, bar, opponent) -> None:
    rows = _rows("player_game_stats")
    rows = rows[rows[stat] >= bar]
    if opponent:
        rows = rows[rows["opponent_team_abbr"] == opponent]
    expected = _latest_game(rows, stat)

    executed = _ok(query)
    assert executed.route == "top_player_games"
    board = executed.to_dict()["sections"]["leaderboard"]
    shown = [(r["player_name"], str(r["game_date"])[:10], int(r[stat])) for r in board]
    assert shown == expected


def test_two_players_clearing_the_bar_in_that_game_are_both_listed() -> None:
    rows = _rows("player_game_stats")
    expected = _latest_game(rows[rows["pts"] >= 35], "pts")
    assert len(expected) >= 2

    board = _ok("last time someone scored 35").to_dict()["sections"]["leaderboard"]
    assert [(r["player_name"], int(r["pts"])) for r in board] == [(n, p) for n, _, p in expected]


@pytest.mark.parametrize(
    "query",
    ["last time someone scored 30 off the bench", "last time a player scored 30 as a starter"],
)
def test_last_time_keeps_a_role_it_cannot_apply(query: str) -> None:
    plain = parse_query(
        query.replace("last time someone scored", "who scored").replace(
            "last time a player scored", "who scored"
        )
    )
    parsed = parse_query(query)
    assert parsed["route_kwargs"].get("unsupported_filters") == plain["route_kwargs"].get(
        "unsupported_filters"
    )
    assert parsed["route_kwargs"].get("unsupported_filters")


def test_last_time_a_named_player_did_it_is_unchanged() -> None:
    parsed = parse_query("last time lebron scored 40")
    assert parsed["route"] == "player_game_finder"
    assert parsed["route_kwargs"]["player"] == "LeBron James"


def test_last_time_in_a_named_season_keeps_it() -> None:
    kwargs = parse_query("last time someone scored 40 against the lakers in 2024-25")[
        "route_kwargs"
    ]
    assert kwargs["season"] == "2024-25"
    assert kwargs["most_recent"] is True


@pytest.mark.parametrize(
    "query",
    [
        "closest games of 2024-25",
        "tightest games in 2024-25",
        "most competitive games of 2024-25",
    ],
)
def test_closest_games_league_wide(query: str) -> None:
    rows = _rows("team_game_stats")
    wins = rows[(rows["season"] == "2024-25") & (rows["wl"] == "W")]
    # A winner's plus-minus is its winning margin.
    margins = sorted(wins["plus_minus"].astype(int).tolist())

    executed = _ok(query)
    assert executed.route == "game_finder"
    finder = executed.to_dict()["sections"]["finder"]
    assert finder
    shown = [int(row["plus_minus"]) for row in finder]
    assert shown == margins[: len(shown)]


def test_team_closest_games_unchanged() -> None:
    kwargs = parse_query("lakers closest games")["route_kwargs"]
    assert kwargs["team"] == "LAL"
    assert not kwargs.get("wins_only")


def test_last_time_anyone_is_labelled_with_the_span_searched() -> None:
    # Every season is searched, so the answer is not labelled with the
    # default season.
    from nbatools.commands._seasons import resolve_career

    executed = _ok("last time a player scored 40 against the lakers")
    start, end = resolve_career("Regular Season")
    assert executed.metadata.get("season") is None
    assert (executed.metadata["start_season"], executed.metadata["end_season"]) == (start, end)
