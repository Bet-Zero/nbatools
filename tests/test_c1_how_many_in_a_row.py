""" "How many games in a row have the Lakers won" is the current streak
(2026-12-09).

It counted every Lakers win this season. With "have/has" it now asks for the
run alive at the latest game, as "Lakers current winning streak" does; "how
many in a row did they win in 2024-25" is the longest run that season.
Expected lengths are counted with pandas from the fixture.
"""

import pytest

from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _team_games(team: str, season: str = "2025-26"):
    games = data_read_csv(f"raw/team_game_stats/{season}_regular_season.csv")
    return games[games["team_abbr"] == team].sort_values("game_date")


def _current_run(flags) -> int:
    run = 0
    for flag in reversed(list(flags)):
        if not flag:
            break
        run += 1
    return run


def _longest_run(flags) -> int:
    best = run = 0
    for flag in flags:
        run = run + 1 if flag else 0
        best = max(best, run)
    return best


def _streak(query: str) -> dict:
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason)
    return result.result.to_dict()["sections"]["streak"][0]


@pytest.mark.parametrize(
    "query,team,outcome",
    [
        ("how many games in a row have the lakers won", "LAL", "W"),
        ("how many games have the lakers won in a row", "LAL", "W"),
        ("how many straight have the knicks won", "NYK", "W"),
        ("how many in a row have the celtics lost", "BOS", "L"),
    ],
)
def test_how_many_in_a_row_now_is_the_current_streak(query, team, outcome):
    expected = _current_run(_team_games(team)["wl"] == outcome)
    assert _streak(query)["streak_length"] == expected


def test_it_matches_the_current_streak_wording():
    assert _streak("how many games in a row have the lakers won") == _streak(
        "lakers current winning streak"
    )


def test_past_tense_in_a_season_is_the_longest_run():
    expected = _longest_run(_team_games("LAL", "2024-25")["wl"] == "W")
    assert _streak("how many games in a row did the lakers win in 2024-25")["streak_length"] == (
        expected
    )


def _parsed_streak(query: str) -> dict:
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query(query)
    return parsed.get("team_streak_request") or parsed.get("streak_request") or {}


@pytest.mark.parametrize(
    "query,season,team,outcome",
    [
        ("how many games in a row have the lakers won in 2024-25", "2024-25", "LAL", "W"),
        ("how many games in a row have the lakers won last season", "2024-25", "LAL", "W"),
        ("how many straight games have the celtics lost in 2023-24", "2023-24", "BOS", "L"),
    ],
)
def test_a_named_past_season_is_its_longest_run_not_an_active_one(query, season, team, outcome):
    expected = _longest_run(_team_games(team, season)["wl"] == outcome)
    row = _streak(query)
    assert row["streak_length"] == expected
    assert not _parsed_streak(query).get("current")


@pytest.mark.parametrize(
    "query",
    [
        # Past tense, and stat runs, keep the longest-run reading.
        "how many straight games did lebron have 30 points",
        "how many straight 30 point games has lebron had",
        "how many in a row has lebron had a triple double",
        "how many consecutive games have the lakers won all time",
    ],
)
def test_only_a_present_win_or_loss_run_is_read_as_current(query):
    assert not _parsed_streak(query).get("current")


def test_road_games_in_a_row_is_the_current_road_run():
    games = _team_games("LAL")
    road = games[games["is_away"] == 1]
    expected = _current_run(road["wl"] == "W")
    assert _streak("how many road games have the lakers won in a row")["streak_length"] == (
        expected
    )


@pytest.mark.parametrize(
    "query,outcome",
    [
        ("how many games in a row has lebron won", "W"),
        ("how many straight games has lebron lost", "L"),
    ],
)
def test_a_player_win_or_loss_question_keeps_the_outcome(query, outcome):
    # A team's run is not a player's; it must not become a count of every game.
    games = data_read_csv("raw/player_game_stats/2025-26_regular_season.csv")
    lebron = games[games["player_name"] == "LeBron James"]
    result = execute_natural_query(query)
    assert result.result_status == "ok"
    count = result.result.to_dict()["sections"]["count"][0]["count"]
    assert count == int((lebron["wl"] == outcome).sum())
    assert count != len(lebron)


def test_an_unresolved_they_is_not_every_teams_run():
    assert execute_natural_query("how many in a row have they won").result_status != "ok"


def test_plain_how_many_wins_is_still_a_count():
    result = execute_natural_query("how many games have the lakers won")
    assert result.result_status == "ok"
    assert "count" in result.result.to_dict()["sections"]


@pytest.mark.parametrize(
    "query,team",
    [
        ("how many games in a row have the los angeles lakers won", "LAL"),
        ("how many games have the golden state warriors won in a row", "GSW"),
        ("how many in a row have the lakers won most recently", "LAL"),
    ],
)
def test_full_team_names_and_most_recently_are_the_current_run(query, team):
    expected = _current_run(_team_games(team)["wl"] == "W")
    assert _streak(query)["streak_length"] == expected


@pytest.mark.parametrize(
    "query",
    [
        # Not a run of games.
        "how many seasons have the lakers won in a row",
        "how many road trips have the lakers won in a row",
        # The run is in a side clause; the question is about something else.
        "how many games did the knicks play after they lost in a row",
        "how many people think the lakers have won in a row",
    ],
)
def test_other_units_and_side_clauses_are_not_a_game_streak(query):
    from nbatools.commands.natural_query import parse_query

    assert parse_query(query)["route"] != "team_streak_finder"
