""" "First time ..." questions answer with the earliest game (2026-12-08).

"first time LeBron scored 30", "LeBron's first 30 point game" and "when did
the Lakers first score 130" listed every match in stat order. They now give
the earliest game, from every season unless a season is named.

Expected dates are read with pandas from the fixture (regular seasons
2023-24 to 2025-26).
"""

import pandas as pd
import pytest

from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

SEASONS = ("2023-24", "2024-25", "2025-26")


def _all(kind: str, seasons=SEASONS):
    return pd.concat(
        [data_read_csv(f"raw/{kind}/{season}_regular_season.csv") for season in seasons]
    )


def _lebron(seasons=SEASONS):
    frame = _all("player_game_stats", seasons)
    return frame[frame["player_name"] == "LeBron James"]


def _earliest(frame) -> str:
    return min(str(d)[:10] for d in frame["game_date"])


def _one_game(query: str) -> dict:
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason, result.metadata)
    rows = result.result.to_dict()["sections"]["finder"]
    assert len(rows) == 1, (query, len(rows))
    return rows[0]


@pytest.mark.parametrize(
    "query",
    [
        "first time lebron scored 30",
        "the first time lebron scored 30",
        "lebron first 30 point game",
        "lebron first game with 30 points",
        "when did lebron first score 30",
    ],
)
def test_first_30_point_game_in_any_season(query):
    games = _lebron()
    row = _one_game(query)
    assert row["pts"] >= 30
    assert str(row["game_date"])[:10] == _earliest(games[games["pts"] >= 30])


def test_a_named_season_keeps_the_search_in_it():
    games = _lebron(("2025-26",))
    row = _one_game("first time lebron scored 30 in 2025-26")
    assert str(row["game_date"])[:10] == _earliest(games[games["pts"] >= 30])


def test_first_triple_double():
    games = _lebron()
    tens = (games[["pts", "reb", "ast", "stl", "blk"]] >= 10).sum(axis=1)
    row = _one_game("lebron first triple double")
    assert str(row["game_date"])[:10] == _earliest(games[tens >= 3])


def test_team_first_score():
    games = _all("team_game_stats").query("team_abbr == 'LAL' and pts >= 130")
    row = _one_game("first time lakers scored 130")
    assert str(row["game_date"])[:10] == _earliest(games)


@pytest.mark.parametrize(
    "query", ["lakers first win against the celtics", "first time the lakers beat the celtics"]
)
def test_first_win_against_a_team(query):
    games = _all("team_game_stats").query(
        "team_abbr == 'LAL' and opponent_team_abbr == 'BOS' and wl == 'W'"
    )
    row = _one_game(query)
    assert row["wl"] == "W" and row["opponent_team_abbr"] == "BOS"
    assert str(row["game_date"])[:10] == _earliest(games)


def test_the_answer_says_which_seasons_were_searched():
    result = execute_natural_query("first time lebron scored 30")
    assert result.metadata["start_season"] == "1996-97"
    assert result.metadata["end_season"] == "2025-26"


@pytest.mark.parametrize(
    "query,route",
    [
        ("lakers first round record", "playoff_history"),
        ("first time lakers made the playoffs", "playoff_appearances"),
    ],
)
def test_other_first_wording_is_unchanged(query, route):
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query(query)
    assert parsed["route"] == route
    assert "first_qualifying_game" not in (parsed.get("notes") or [])


def _parsed(query: str) -> dict:
    from nbatools.commands.natural_query import parse_query

    return parse_query(query)


def test_at_least_is_a_bar_not_a_ranking():
    games = _lebron()
    row = _one_game("first time lebron scored at least 30")
    assert str(row["game_date"])[:10] == _earliest(games[games["pts"] >= 30])


def test_first_win_of_the_season_stays_in_this_season():
    games = _all("team_game_stats", ("2025-26",)).query("team_abbr == 'LAL' and wl == 'W'")
    row = _one_game("lakers first win of the season")
    assert str(row["game_date"])[:10] == _earliest(games)


@pytest.mark.parametrize(
    "query",
    ["lebron first 30 point game of the season", "first time in the season lebron scored 30"],
)
def test_first_game_of_the_season_stays_in_this_season(query):
    games = _lebron(("2025-26",))
    row = _one_game(query)
    assert str(row["game_date"])[:10] == _earliest(games[games["pts"] >= 30])
    assert not _parsed(query).get("all_seasons_fallback")


@pytest.mark.parametrize(
    "query",
    ["first time lebron scored 30 in the playoffs", "lebron first double double in the playoffs"],
)
def test_a_widened_search_drops_the_one_season_note(query):
    parsed = _parsed(query)
    assert parsed["route_kwargs"]["start_season"] == "1996-97"
    assert not any(n.startswith("no season specified: defaulted") for n in parsed["notes"])


@pytest.mark.parametrize(
    "query", ["lebron first 30 point game with the heat", "first time lebron scored 30"]
)
def test_a_widened_search_is_not_run_twice_and_says_where_the_data_starts(query):
    parsed = _parsed(query)
    assert not parsed.get("all_seasons_fallback")
    assert (
        "career_span: covers 1996-97 onward; earlier seasons are not in the data" in parsed["notes"]
    )


@pytest.mark.parametrize(
    "query",
    [
        "games since the first time lebron scored 30",
        "lebron games since the first time he scored 40",
        "first time lebron and ad both scored 30",
        "first time lebron and ad scored 30",
        "first time two lakers scored 30 in the same game",
    ],
)
def test_since_and_group_wording_is_not_one_players_first_game(query):
    parsed = _parsed(query)
    assert "first_qualifying_game" not in (parsed.get("notes") or [])
    assert (parsed.get("route_kwargs") or {}).get("limit") != 1


@pytest.mark.parametrize(
    "query", ["lakers first win of the regular season", "lakers first win of the playoffs"]
)
def test_first_win_of_the_regular_season_or_playoffs_is_not_widened(query):
    parsed = _parsed(query)
    assert parsed["route_kwargs"].get("start_season") != "1996-97"
    assert not parsed.get("all_seasons_fallback")


@pytest.mark.parametrize(
    "query",
    [
        "first time lebron scored 30 and he had 10 assists",
        "first time lebron scored 30 and also had 10 rebounds",
    ],
)
def test_a_pronoun_after_and_is_still_one_players_first_game(query):
    parsed = _parsed(query)
    assert "first_qualifying_game" in parsed["notes"]
    assert parsed["route_kwargs"]["limit"] == 1


def test_in_the_regular_season_only_names_the_season_type():
    parsed = _parsed("first time lebron scored 30 in the regular season")
    assert parsed["route_kwargs"]["start_season"] == "1996-97"
