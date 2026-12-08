"""Team record wording with a player in or out (2026-12-08).

"Bucks with Giannis this season" was read as Giannis's own games with an
unsupported with-player filter, and "how do the Nuggets do when Jokic doesn't
play" as a game summary instead of the team's record.
"""

import pytest

from nbatools.commands.natural_query import parse_query

pytestmark = pytest.mark.query


@pytest.mark.parametrize(
    ("query", "team", "with_player"),
    [
        ("Bucks with Giannis this season", "MIL", "Giannis Antetokounmpo"),
        ("celtics with tatum", "BOS", "Jayson Tatum"),
        ("Lakers with Austin Reaves this season", "LAL", "Austin Reaves"),
    ],
)
def test_team_with_player_is_the_team_record(query, team, with_player):
    parsed = parse_query(query)
    assert parsed["route"] == "team_record"
    kwargs = parsed["route_kwargs"]
    assert kwargs["team"] == team
    assert kwargs["with_player"] == with_player
    assert not kwargs.get("unsupported_filters")


@pytest.mark.parametrize(
    ("query", "team", "without_player"),
    [
        ("how do the nuggets do when jokic doesn't play", "DEN", "Nikola Jokić"),
        ("how do the lakers do without lebron", "LAL", "LeBron James"),
        ("how does denver do without jokic", "DEN", "Nikola Jokić"),
    ],
)
def test_how_do_they_do_without_him_is_the_team_record(query, team, without_player):
    parsed = parse_query(query)
    assert parsed["route"] == "team_record"
    assert parsed["route_kwargs"]["team"] == team
    assert parsed["route_kwargs"]["without_player"] == without_player


@pytest.mark.parametrize(
    "query",
    [
        "Lakers games with LeBron",
        "bucks with giannis points",
        "Lakers with LeBron stats",
    ],
)
def test_stat_or_game_wording_keeps_the_player_answer(query):
    assert parse_query(query)["route"] != "team_record"


def test_record_wording_is_unchanged():
    parsed = parse_query("Warriors record with Curry and without Klay 2019-20")
    assert parsed["route"] == "team_record"
    kwargs = parsed["route_kwargs"]
    assert (kwargs["with_player"], kwargs["without_player"]) == ("Stephen Curry", "Klay Thompson")


@pytest.mark.parametrize(
    "query",
    [
        "lakers vs clippers all time",
        "lakers versus clippers all-time",
        "lakers vs clippers all time home",
    ],
)
def test_all_time_team_vs_team_is_their_head_to_head_record(query):
    parsed = parse_query(query)
    assert parsed["route"] == "team_matchup_record"
    kwargs = parsed["route_kwargs"]
    assert {kwargs["team_a"], kwargs["team_b"]} == {"LAL", "LAC"}
    assert kwargs["start_season"] == "1996-97"


@pytest.mark.parametrize(
    ("query", "route"),
    [
        ("lakers vs clippers", "team_compare"),
        ("lakers vs clippers all time points", "team_compare"),
        ("compare lakers and clippers all time", "team_compare"),
        ("lakers vs clippers all time best game", "team_compare"),
        ("lakers vs clippers all time games", "team_compare"),
    ],
)
def test_other_team_vs_team_wording_is_unchanged(query, route):
    assert parse_query(query)["route"] == route


@pytest.mark.parametrize(
    "query",
    ["who won the 2016 finals", "who won the finals in 2016", "who won the 2016 nba finals"],
)
def test_who_won_the_finals_is_the_title_question(query):
    parsed = parse_query(query)
    assert parsed["route"] == "playoff_appearances"
    assert parsed["route_kwargs"]["season"] == "2015-16"
    assert parsed["route_kwargs"]["playoff_round"] == "04"


def test_finals_mvp_is_not_the_title_question():
    assert parse_query("who won the 2016 finals mvp")["route"] != "playoff_appearances"


@pytest.mark.parametrize(
    ("query", "team", "season"),
    [
        ("Nuggets 2023 playoff run", "DEN", "2022-23"),
        ("warriors postseason run 2022", "GSW", "2021-22"),
    ],
)
def test_a_team_playoff_run_is_its_playoff_record(query, team, season):
    parsed = parse_query(query)
    assert parsed["route"] == "team_record"
    kwargs = parsed["route_kwargs"]
    assert (kwargs["team"], kwargs["season"], kwargs["season_type"]) == (team, season, "Playoffs")


def test_a_playoff_run_with_stats_wording_stays_a_game_list():
    assert parse_query("nuggets 2023 playoff run stats")["route"] == "game_finder"
