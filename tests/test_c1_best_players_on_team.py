""" "best players on the Warriors" names no stat, like "best player on the
Lakers" (a documented subjective refusal), so it refuses too. It was read as a
Warriors game list. A stat ranks the team's players; "when their best players
rest" stays an availability filter."""

import pytest

from nbatools.commands.natural_query import parse_query

pytestmark = pytest.mark.parser


@pytest.mark.parametrize(
    "query",
    [
        "best players on the warriors this season",
        "who are the best players on the lakers",
        "warriors best players",
        "best players for the celtics",
    ],
)
def test_best_players_on_a_team_refuses(query):
    parsed = parse_query(query)
    assert parsed["route"] is None
    assert parsed["route_kwargs"].get("unsupported_filters") == ["subjective_query"]


@pytest.mark.parametrize(
    "query",
    ["best players on the warriors in scoring", "best players on the warriors by points per game"],
)
def test_best_players_with_a_stat_rank_the_team(query):
    parsed = parse_query(query)
    assert parsed["route"] == "season_leaders"
    assert (parsed["route_kwargs"]["team"], parsed["route_kwargs"]["stat"]) == ("GSW", "pts")


@pytest.mark.parametrize(
    "query",
    ["lakers record when their best players rest", "lakers record when their best players play"],
)
def test_best_players_resting_is_not_this_refusal(query):
    parsed = parse_query(query)
    assert parsed["route"] == "team_record"
    assert "subjective_query" not in (parsed["route_kwargs"].get("unsupported_filters") or [])
