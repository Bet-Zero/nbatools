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
    "query",
    [
        "lebron stats vs the celtics",
        "lebron points this season",
        "compare the lakers and celtics",
        "lakers or celtics over 130 points",
    ],
)
def test_neighbours_keep_their_route(query):
    parsed = parse_query(query)
    assert parsed["route"] != "player_compare" or parsed.get("player_a")
    assert "unresolved_player" not in (parsed["route_kwargs"].get("unsupported_filters") or [])


def test_the_refusal_names_the_candidates():
    result = execute_natural_query("who's better this season tatum or brown")
    assert result.result_status == "no_result"
    note = " ".join(result.result.notes)
    assert "'brown'" in note
    assert "Jaylen Brown" in note
    assert "no one-player answer" in note
