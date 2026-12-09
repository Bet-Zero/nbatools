""" "last time ... since <season>" and "first time ... in the last 2 seasons"
give one game from the span, not a summary of it (2026-12-09).

Any span of seasons sent a player's or team's question to the summary, so
"last time LeBron scored 30 since 2024-25" averaged his games. Expected games
are read with pandas from the fixture (regular seasons 2023-24 to 2025-26).
"""

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _games(kind: str, seasons) -> pd.DataFrame:
    return pd.concat(
        [data_read_csv(f"raw/{kind}/{season}_regular_season.csv") for season in seasons]
    )


def _lebron_30(seasons) -> pd.DataFrame:
    frame = _games("player_game_stats", seasons)
    return frame[(frame["player_name"] == "LeBron James") & (frame["pts"] >= 30)]


def _dates(frame) -> list[str]:
    return sorted(str(d)[:10] for d in frame["game_date"])


def _one_game(query: str) -> dict:
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason)
    rows = result.result.to_dict()["sections"]["finder"]
    assert len(rows) == 1, (query, len(rows))
    return rows[0]


@pytest.mark.parametrize(
    "query,seasons",
    [
        ("last time lebron scored 30 since 2024-25", ("2024-25", "2025-26")),
        ("last time lebron scored 30 since 2023", ("2023-24", "2024-25", "2025-26")),
        ("last time lebron scored 30 from 2023-24 to 2024-25", ("2023-24", "2024-25")),
    ],
)
def test_last_time_over_a_span(query, seasons):
    row = _one_game(query)
    assert str(row["game_date"])[:10] == _dates(_lebron_30(seasons))[-1]


def test_first_time_over_the_last_two_seasons():
    row = _one_game("first time lebron scored 30 in the last 2 seasons")
    assert str(row["game_date"])[:10] == _dates(_lebron_30(("2024-25", "2025-26")))[0]


def test_team_first_win_against_a_team_over_a_span():
    games = _games("team_game_stats", ("2024-25", "2025-26")).query(
        "team_abbr == 'LAL' and opponent_team_abbr == 'BOS' and wl == 'W'"
    )
    row = _one_game("lakers first win against boston since 2024-25")
    assert str(row["game_date"])[:10] == _dates(games)[0]


def test_team_last_win_over_a_span():
    games = _games("team_game_stats", ("2024-25", "2025-26")).query(
        "team_abbr == 'LAL' and wl == 'W'"
    )
    row = _one_game("lakers last win since 2024-25")
    assert str(row["game_date"])[:10] == _dates(games)[-1]


@pytest.mark.parametrize(
    "query,route",
    [
        ("lebron stats since 2024-25", "player_game_summary"),
        ("lakers record since 2024-25", "team_record"),
        ("games since the first time lebron scored 30 since 2024-25", None),
    ],
)
def test_summaries_over_a_span_are_unchanged(query, route):
    parsed = parse_query(query)
    if route:
        assert parsed["route"] == route
    assert (parsed.get("route_kwargs") or {}).get("limit") != 1


@pytest.mark.parametrize(
    "query",
    [
        "lakers first win of each season since 2023-24",
        "lakers first win in every season since 2023-24",
        "lebron first 30 point game per season since 2023-24",
        "lebron first 30 point game in each of the last 3 seasons",
        "last time lebron scored 30 each season since 2023-24",
    ],
)
def test_per_season_wording_keeps_the_by_season_answer(query):
    # One game per season is asked; a single game for the span would hide it.
    # The by-season summary, as before this change.
    parsed = parse_query(query)
    assert parsed["route"] in {"player_game_summary", "game_summary"}
    assert "first_qualifying_game" not in (parsed.get("notes") or [])


@pytest.mark.parametrize(
    "query",
    [
        "lebron stats since 2024-25 until his first triple double",
        "lebron games since 2024-25 before his first 30 point game",
        "lebron stats since 2024-25 after his last triple double",
    ],
)
def test_games_around_a_first_or_last_game_are_not_that_game(query):
    parsed = parse_query(query)
    assert "first_qualifying_game" not in (parsed.get("notes") or [])
    assert (parsed.get("route_kwargs") or {}).get("limit") != 1
