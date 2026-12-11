"""C1: everyday questions about a player.

- "how many straight games has lebron scored 25": the run alive now, as
  "current streak" is. This gave his longest run.
- "is lebron averaging 25 points this season", "is curry shooting 40 percent
  from three": the season averages. These listed his games over the number.
- "lebron and luka last 5 games", "last 5 games lebron and luka", "lebron and
  luka stats": both players compared. These answered for LeBron alone, or
  refused.

Expected values come from the raw fixture rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


def _games(player: str, seasons=("2023-24", "2024-25", "2025-26")) -> pd.DataFrame:
    rows = pd.concat([pd.read_csv(_RAW / f"{season}_regular_season.csv") for season in seasons])
    return rows[rows["player_name"] == player].sort_values(["game_date", "game_id"])


def _ok(query: str):
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", executed.result_reason
    return executed


def _current_run(values: list[bool]) -> int:
    run = 0
    for hit in reversed(values):
        if not hit:
            break
        run += 1
    return run


@pytest.mark.parametrize(
    ("query", "bar"),
    [
        ("how many straight games has lebron scored 20", 20),
        ("how many games in a row has lebron scored 15", 15),
        ("how many consecutive games has lebron scored 10", 10),
    ],
)
def test_how_many_straight_games_has_is_the_current_run(query: str, bar: int) -> None:
    expected = _current_run((_games("LeBron James")["pts"] >= bar).tolist())
    assert expected > 0
    parsed = parse_query(query)
    assert parsed["route_kwargs"]["current"] is True
    assert (
        parsed["route_kwargs"]["current"]
        == parse_query(f"lebron current streak of {bar} point games")["route_kwargs"]["current"]
    )
    executed = _ok(query)
    streaks = executed.to_dict()["sections"]["streak"]
    assert int(streaks[0]["games"]) == expected
    assert streaks[0]["is_active"] == 1


@pytest.mark.parametrize(
    "query",
    [
        "how many straight 30 point games has lebron had",
        "how many straight games has lebron scored 25 in his career",
    ],
)
def test_longest_run_readings_unchanged(query: str) -> None:
    assert not parse_query(query)["route_kwargs"].get("current")


@pytest.mark.parametrize(
    ("query", "player", "season"),
    [
        ("is lebron averaging 25 points in 2024-25", "LeBron James", "2024-25"),
        ("is lebron averaging over 25 ppg in 2024-25?", "LeBron James", "2024-25"),
        ("is curry shooting 40 percent from three in 2024-25", "Stephen Curry", "2024-25"),
        ("is curry shooting 40% from 3 in 2024-25", "Stephen Curry", "2024-25"),
    ],
)
def test_is_he_averaging_is_his_season_summary(query: str, player: str, season: str) -> None:
    games = _games(player, (season,))
    executed = _ok(query)
    assert executed.route == "player_game_summary"
    summary = executed.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(games)
    assert summary["pts_avg"] == pytest.approx(games["pts"].mean(), abs=0.05)


@pytest.mark.parametrize(
    ("query", "last_n"),
    [
        ("lebron and luka last 5 games", 5),
        ("last 5 games lebron and luka", 5),
        ("lebron james and luka doncic in the last 10 games", 10),
    ],
)
def test_two_players_last_n_games_compared(query: str, last_n: int) -> None:
    executed = _ok(query)
    assert executed.route == "player_compare"
    rows = executed.to_dict()["sections"]["summary"]
    by_name = {row["player_name"]: row for row in rows}
    for name in ("LeBron James", "Luka Dončić"):
        games = _games(name, ("2025-26",)).tail(last_n)
        assert by_name[name]["games"] == len(games)
        assert by_name[name]["pts_avg"] == pytest.approx(games["pts"].mean(), abs=0.05)


@pytest.mark.parametrize(
    "query", ["lebron and luka stats", "lebron and luka 2024-25", "curry and klay 2024-25"]
)
def test_two_players_stats_compared(query: str) -> None:
    parsed = parse_query(query)
    assert parsed["route"] == "player_compare"
    assert not parsed["route_kwargs"].get("unsupported_filters")


def test_two_teams_unchanged() -> None:
    assert parse_query("lakers and celtics last 5 games")["route"] == "team_compare"


@pytest.mark.parametrize(
    "query",
    [
        "is lebron averaging 25 points and 8 assists in 2024-25",
        "is lebron averaging 25 points, 7 rebounds and 8 assists in 2024-25",
    ],
)
def test_every_number_in_is_he_averaging_is_the_question(query: str) -> None:
    # Never a game filter: that would average only the games over it.
    games = _games("LeBron James", ("2024-25",))
    executed = _ok(query)
    assert executed.route == "player_game_summary"
    assert not executed.metadata.get("min_value")
    summary = executed.to_dict()["sections"]["summary"][0]
    assert summary["games"] == len(games)
    assert summary["ast_avg"] == pytest.approx(games["ast"].mean(), abs=0.05)


@pytest.mark.parametrize(
    ("query", "route"),
    [
        ("are any players averaging 30 points", "season_leaders"),
        ("is any player averaging 30 points", "season_leaders"),
        ("are any rookies averaging 20 points", "season_leaders"),
    ],
)
def test_league_averaging_questions_unchanged(query: str, route: str) -> None:
    assert parse_query(query)["route"] == route


def test_team_bench_averaging_still_refused() -> None:
    kwargs = parse_query("is the lakers bench averaging 40 points")["route_kwargs"]
    assert "team_bench_scoring" in (kwargs.get("unsupported_filters") or [])
