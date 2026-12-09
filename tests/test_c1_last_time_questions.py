""" "Last time ..." questions answer with the single most recent game (2026-12-08).

- "last time LeBron scored 20" (no "the") listed every 20-point game in
  points order; "last time Jokic had a triple double" listed them all.
- "last time the Lakers played the Celtics" read the Celtics as the team
  and dropped the Lakers; "faced" did the same.
- "last time the Lakers beat the Celtics" and "when did the Lakers last beat
  the Celtics" listed every win.

Expected dates are read with pandas from the fixture (regular season
2025-26, the fixture's current season).
"""

import pytest

from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _team_games():
    return data_read_csv("raw/team_game_stats/2025-26_regular_season.csv")


def _lebron():
    frame = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    return frame[frame["player_name"] == "LeBron James"]


def _latest(frame) -> str:
    return max(str(d)[:10] for d in frame["game_date"])


def _one_game(query: str) -> dict:
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason, result.metadata)
    rows = result.result.to_dict()["sections"]["finder"]
    assert len(rows) == 1, (query, len(rows))
    return rows[0]


def _date(row) -> str:
    return str(row["game_date"])[:10]


@pytest.mark.parametrize(
    "query",
    ["last time lebron scored 20", "the last time lebron scored 20"],
)
def test_last_20_point_game(query):
    games = _lebron()
    assert _date(_one_game(query)) == _latest(games[games["pts"] >= 20])


def test_last_triple_double():
    # None in 2025-26; with no season named, every season is searched.
    import pandas as pd

    games = pd.concat(
        [
            data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
            for season in ("2023-24", "2024-25", "2025-26")
        ]
    )
    games = games[games["player_name"] == "LeBron James"]
    tens = (games[["pts", "reb", "ast", "stl", "blk"]] >= 10).sum(axis=1)
    assert _date(_one_game("last time lebron had a triple double")) == _latest(games[tens >= 3])


@pytest.mark.parametrize(
    "query",
    [
        "last time lakers played celtics",
        "last time the lakers played the celtics",
        "when was the last time the lakers played the celtics",
        "last time lakers faced celtics",
    ],
)
def test_last_meeting(query):
    games = _team_games().query("team_abbr == 'LAL' and opponent_team_abbr == 'BOS'")
    row = _one_game(query)
    assert row["team_abbr"] == "LAL" and row["opponent_team_abbr"] == "BOS"
    assert _date(row) == _latest(games)


@pytest.mark.parametrize(
    "query,wl",
    [
        ("last time lakers beat celtics", "W"),
        ("when did the lakers last beat the celtics", "W"),
        ("when did the lakers last lose to the celtics", "L"),
    ],
)
def test_last_win_or_loss_against(query, wl):
    games = _team_games().query("team_abbr == 'LAL' and opponent_team_abbr == 'BOS' and wl == @wl")
    row = _one_game(query)
    assert row["wl"] == wl
    assert _date(row) == _latest(games)


def test_player_last_game_against_a_team():
    games = _lebron()
    games = games[games["opponent_team_abbr"] == "BOS"]
    row = _one_game("last time lebron played celtics")
    assert row["opponent_team_abbr"] == "BOS"
    assert _date(row) == _latest(games)


def test_playing_a_team_keeps_the_subject():
    result = execute_natural_query("lakers record when playing the celtics")
    assert result.result_status == "ok"
    assert result.metadata.get("team") == "LAL"
    assert result.metadata.get("opponent") == "BOS"


def test_a_season_question_is_not_one_game():
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query("when did the lakers last make the playoffs")
    assert parsed["route"] == "playoff_appearances"
    assert parsed.get("last_n") is None


def _all_lebron():
    import pandas as pd

    frame = pd.concat(
        [
            data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
            for season in ("2023-24", "2024-25", "2025-26")
        ]
    )
    return frame[frame["player_name"] == "LeBron James"]


@pytest.mark.parametrize(
    "query",
    [
        "last time lebron scored 35 against the warriors",
        "the last time lebron scored 35 against the warriors",
    ],
)
def test_an_older_season_is_searched(query):
    # The latest such game is two seasons back in the fixture.
    games = _all_lebron().query("pts >= 35 and opponent_team_abbr == 'GSW'")
    row = _one_game(query)
    assert _date(row) == _latest(games)
    result = execute_natural_query(query)
    assert result.metadata["start_season"] == "1996-97"


def test_older_season_with_when_did_wording():
    games = _all_lebron().query("reb >= 15")
    assert _date(_one_game("when did lebron last have 15 rebounds")) == _latest(games)


def test_teams_that_played_a_team_is_unchanged():
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query("teams that played the celtics")
    assert "against" not in parsed["normalized_query"]


def test_since_the_last_time_is_not_that_one_game():
    from nbatools.commands.natural_query import parse_query

    assert parse_query("lebron games since the last time he scored 40").get("last_n") != 1


def test_group_words_elsewhere_keep_the_played_rewrite():
    # "who played the most minutes" is a group; "the lakers played the
    # celtics" later in the question still names Boston as the opponent.
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query("who played the most minutes the last time the lakers played the celtics")
    assert parsed["route_kwargs"].get("team") == "LAL"
    assert parsed["route_kwargs"].get("opponent") == "BOS"


def test_a_board_question_is_not_widened_to_every_season():
    from nbatools.commands.natural_query import parse_query

    kwargs = parse_query("who scored the most the last time the lakers played the celtics")[
        "route_kwargs"
    ]
    assert kwargs.get("start_season") != "1996-97"


def test_a_widened_playoff_search_drops_the_default_note():
    result = execute_natural_query("last time lakers played the nuggets in the playoffs")
    assert result.result_status == "ok"
    assert result.metadata["start_season"] == "1996-97"
    assert not any("defaulted" in n for n in result.metadata.get("notes") or [])


@pytest.mark.parametrize(
    "query",
    [
        "which game was the last time lebron scored 35 against the warriors",
        "last time lebron scored 35 against the warriors and who won",
    ],
)
def test_who_or_which_without_a_ranking_still_finds_the_game(query):
    games = _all_lebron().query("pts >= 35 and opponent_team_abbr == 'GSW'")
    assert _date(_one_game(query)) == _latest(games)
