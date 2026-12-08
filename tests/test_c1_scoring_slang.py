"""Fan slang for a scoring night is a points bar (2026-12-08).

"sga 30 piece games this season" came back as a season summary.
"""

import pytest

from nbatools.commands.natural_query import parse_query

pytestmark = pytest.mark.query


@pytest.mark.parametrize(
    ("query", "player", "bar"),
    [
        ("sga 30 piece games this season", "Shai Gilgeous-Alexander", 30.0),
        ("SGA 30 Piece games this season", "Shai Gilgeous-Alexander", 30.0),
        ("sga 40-piece", "Shai Gilgeous-Alexander", 40.0),
        ("how many 50 bombs does booker have", "Devin Booker", 50.0),
        ("lebron 30 burger", "LeBron James", 30.0),
    ],
)
def test_slang_is_a_points_bar(query, player, bar):
    parsed = parse_query(query)
    assert parsed["route"] == "player_game_finder"
    kwargs = parsed["route_kwargs"]
    assert (kwargs["player"], kwargs["stat"], kwargs["min_value"]) == (player, "pts", bar)


def test_slang_keeps_a_second_condition():
    kwargs = parse_query("sga 30 piece games with 10 assists")["route_kwargs"]
    assert kwargs["conditions"] == [
        {"stat": "pts", "min_value": 30.0, "max_value": None},
        {"stat": "ast", "min_value": 10.0, "max_value": None},
    ]


def test_question_words_are_not_read_as_a_misspelt_name():
    parsed = parse_query("what did lebron average in 2019-20")
    assert parsed["route"] == "player_game_summary"
    assert parsed["route_kwargs"]["player"] == "LeBron James"
    assert parsed["route_kwargs"]["season"] == "2019-20"
    assert not parsed["route_kwargs"].get("unsupported_filters")


def test_no_season_vs_an_opponent_falls_back_to_every_season():
    assert parse_query("luka doncic stats vs the celtics")["all_seasons_fallback"]
    assert not parse_query("luka stats vs the celtics this season").get("all_seasons_fallback")
    assert not parse_query("luka stats vs the celtics last 5").get("all_seasons_fallback")


@pytest.mark.parametrize(
    ("query", "season"),
    [
        ("steph curry stats 2015 16", "2015-16"),
        ("lebron stats 2019 20", "2019-20"),
        ("jokic 2023 24 averages", "2023-24"),
        ("Lakers record in the bubble season", "2019-20"),
    ],
)
def test_spaced_and_named_seasons(query, season):
    assert parse_query(query)["route_kwargs"]["season"] == season


def test_a_year_then_a_stat_bar_is_not_a_spaced_season():
    kwargs = parse_query("lebron 2019 20 points")["route_kwargs"]
    assert kwargs["season"] != "2019-20"
    assert (kwargs["stat"], kwargs["min_value"]) == ("pts", 20.0)


@pytest.mark.parametrize("query", ["lebron 2019 20 and 10 games", "lebron 2019 20 10 games"])
def test_a_number_used_as_a_bar_is_not_also_the_season(query):
    assert parse_query(query)["route_kwargs"].get("season") != "2019-20"


def test_small_numbers_are_not_scoring_slang():
    assert parse_query("curry 10 bombs")["route_kwargs"].get("min_value") != 10.0
