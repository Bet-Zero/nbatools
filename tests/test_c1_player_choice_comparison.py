"""Comparison wording that names two players: both or an honest refusal (2026-12-08).

"compare LeBron and Jordan" answered for LeBron alone, and "who's better,
Tatum or Brown" was read as two OR clauses and refused as an OR question.
"""

import pytest

from nbatools.commands._constants import contains_boolean_or
from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = pytest.mark.query


@pytest.mark.parametrize(
    ("query", "player_a", "player_b"),
    [
        ("who is better lebron or curry", "LeBron James", "Stephen Curry"),
        ("who's better this season tatum or jaylen brown", "Jayson Tatum", "Jaylen Brown"),
        ("tatum or jaylen brown who is better", "Jayson Tatum", "Jaylen Brown"),
        ("who was the better player, jokic or embiid", "Nikola Jokić", "Joel Embiid"),
        ("compare lebron and curry", "LeBron James", "Stephen Curry"),
        ("who's better karl anthony towns or jokic", "Karl-Anthony Towns", "Nikola Jokić"),
        ("who's better lebron or kd in the playoffs", "LeBron James", "Kevin Durant"),
    ],
)
def test_two_named_players_are_compared(query, player_a, player_b):
    parsed = parse_query(query)
    assert parsed["route"] == "player_compare"
    assert {parsed["player_a"], parsed["player_b"]} == {player_a, player_b}
    assert not parsed["route_kwargs"].get("unsupported_filters")


def test_who_is_better_is_not_an_or_question():
    assert not contains_boolean_or("who's better this season tatum or jaylen brown")
    # A real OR condition is still two clauses.
    assert contains_boolean_or("jokic over 25 points or over 10 rebounds")


@pytest.mark.parametrize(
    ("query", "fragment"),
    [
        ("compare lebron and jordan", "jordan"),
        ("compare lebron and jordan career", "jordan"),
        ("compare tatum and brown this season", "brown"),
        ("who's better this season tatum or brown", "brown"),
        ("lebron vs jordan career", "jordan"),
    ],
)
def test_an_unclear_second_name_refuses_instead_of_one_player(query, fragment):
    parsed = parse_query(query)
    assert parsed["route"] == "player_compare"
    assert parsed["route_kwargs"]["unsupported_filters"] == ["unresolved_player"]
    assert parsed["route_kwargs"]["unresolved_player_fragment"] == fragment


@pytest.mark.parametrize(
    ("query", "route"),
    [
        ("lebron stats vs the celtics", "player_game_summary"),
        ("compare the lakers and celtics", "team_compare"),
        # A stat, scope or split on the second side is not a player name.
        ("compare lebron points and assists", "player_game_summary"),
        ("compare lebron's points and assists", "player_game_summary"),
        ("compare lebron this season and last season", "player_split_summary"),
        ("compare lebron in 2016 and 2018", "player_split_summary"),
        ("compare lebron 2020 and 2021", "player_game_summary"),
        ("compare lebron wins and losses", "player_game_summary"),
        ("compare lebron regular season and playoffs", "player_game_summary"),
        ("compare lebron and his teammates", "player_game_summary"),
        ("compare lebron and the league average", "player_game_summary"),
    ],
)
def test_non_name_sides_keep_their_route(query, route):
    parsed = parse_query(query)
    assert parsed["route"] == route
    assert "unresolved_player" not in (parsed["route_kwargs"].get("unsupported_filters") or [])


@pytest.mark.parametrize(
    "query",
    [
        # Teams, an opponent, or two players on one side: still OR questions,
        # which refuse rather than answer for one side.
        "who's better lakers or celtics",
        "who's better the 2016 warriors or the 1996 bulls",
        "who's better lebron or curry vs the celtics",
        "who's better vs the celtics lebron or curry",
        "who's better lebron or the lakers",
        "who's better lebron curry or durant",
        "who's better lebron and ad or curry",
        "who's better lebron or curry and klay",
        "who's better lebron and ad or curry and klay",
        "who's better lebron or lebron",
        "lakers or celtics over 130 points",
    ],
)
def test_other_or_wordings_stay_or_questions(query):
    assert contains_boolean_or(query)
    assert parse_query(query)["route"] != "player_compare"


def test_the_refusal_names_the_candidates():
    result = execute_natural_query("who's better this season tatum or brown")
    assert result.result_status == "no_result"
    note = " ".join(result.result.notes)
    assert "'brown'" in note
    assert "Jaylen Brown" in note
    assert "no one-player answer" in note
