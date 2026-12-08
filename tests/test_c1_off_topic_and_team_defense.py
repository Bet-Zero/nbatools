"""A city named as a place is not a team question; "best defensive team" ranks
defensive rating (2026-12-08)."""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


@pytest.mark.parametrize(
    "query",
    [
        "best pizza in boston",
        "weather in miami",
        "best seafood near boston",
        "best hotels in new york",
        "fun things to do in denver",
    ],
)
def test_a_city_named_as_a_place_is_refused(query):
    result = execute_natural_query(query)
    assert result.result_status != "ok"
    assert result.route is None
    assert not result.to_dict()["sections"]


@pytest.mark.parametrize(
    "query,route",
    [
        ("celtics games in boston", "game_finder"),
        ("who scored the most in boston", "game_finder"),
        ("lakers record in boston", "team_record"),
        ("lakers in boston last season", "game_finder"),
        ("what happened in boston", "game_finder"),
        ("jokic in denver", "player_game_summary"),
        ("boston", "game_finder"),
    ],
)
def test_basketball_questions_naming_a_city_keep_their_route(query, route):
    assert parse_query(query)["route"] == route


def _fixture_ratings(stat: str) -> dict[int, float]:
    from nbatools.data_source import data_read_csv

    frame = data_read_csv("raw/team_season_advanced/2025-26_regular_season.csv")
    return dict(zip(frame["team_id"], frame[stat], strict=True))


@pytest.mark.parametrize(
    "query,stat,lowest_first",
    [
        ("best defensive team 2025-26", "def_rating", True),
        ("who was the best defensive team in 2025-26", "def_rating", True),
        ("worst defensive team 2025-26", "def_rating", False),
        ("worst defense 2025-26", "def_rating", False),
        ("best offensive team 2025-26", "off_rating", False),
        ("worst offensive team 2025-26", "off_rating", True),
    ],
)
def test_one_team_defense_and_offense_wording_ranks_the_rating(query, stat, lowest_first):
    ratings = _fixture_ratings(stat)
    expected = (min if lowest_first else max)(ratings.values())
    result = execute_natural_query(query)
    assert result.route == "season_team_leaders"
    assert result.metadata["stat"] == stat
    first = result.result.to_dict()["sections"]["leaderboard"][0]
    assert first[stat] == pytest.approx(expected)


def test_all_defensive_team_is_not_a_team_board():
    assert parse_query("lebron all defensive team")["route"] != "season_team_leaders"


def test_a_missing_season_rating_says_which_rating(monkeypatch):
    # Before a season's team ratings are published the board refuses and says
    # so; it does not rank points allowed in its place.
    from nbatools.commands import season_team_leaders

    monkeypatch.setattr(season_team_leaders, "_merge_advanced_if_available", lambda df, path: df)
    result = execute_natural_query("best defensive team 2025-26")
    assert result.result_status != "ok"
    notes = [*result.result.notes, *(result.metadata.get("notes") or [])]
    assert any("Defensive rating isn't in the 2025-26 team data yet" in n for n in notes), notes
