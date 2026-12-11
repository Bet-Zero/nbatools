"""C1: "on the <team>" right after a scoring verb names the opponent.

"who scored 40 on the lakers" listed the Lakers' own team games with 40+
points, "lebron scored 40 on the celtics" looked for LeBron games for Boston
(none) and "most points scored on the lakers" ranked the Lakers' own
scorers. Each now reads the Lakers (Celtics) as the opponent, as "against"
does. "who on the lakers scored 30", "players on the lakers" and "lebron on
the lakers" still name the team.

Expected values come from the raw fixture player game rows, not the engine.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]

_RAW = Path("qa/fixtures/query_engine_sample/data/raw/player_game_stats")


def _games() -> pd.DataFrame:
    return pd.read_csv(_RAW / "2024-25_regular_season.csv")


def _kwargs(query: str) -> dict:
    return parse_query(query)["route_kwargs"]


@pytest.mark.parametrize(
    "query,opponent",
    [
        ("who scored 40 on the lakers", "LAL"),
        ("who dropped 40 on the lakers 2024-25", "LAL"),
        ("which players scored 40 on the lakers", "LAL"),
        ("who put up 40 on boston", "BOS"),
        ("who scored 30+ on boston", "BOS"),
        ("who scored 30 or more on boston", "BOS"),
        ("who had 15 assists on the knicks", "NYK"),
        ("lebron scored 40 on the celtics", "BOS"),
        ("lebron had 30 points and 10 rebounds on the warriors", "GSW"),
        ("most points scored on the lakers", "LAL"),
        ("celtics players who scored 30 on the lakers", "LAL"),
    ],
)
def test_on_after_a_scoring_verb_is_the_opponent(query, opponent):
    kwargs = _kwargs(query)
    assert kwargs.get("opponent") == opponent
    assert kwargs.get("team") == ("BOS" if query.startswith("celtics") else None)


@pytest.mark.parametrize(
    "query,team",
    [
        ("who on the lakers scored 30", "LAL"),
        ("lebron on the lakers", "LAL"),
        ("who scored 30 for the lakers", "LAL"),
        # No bar: "scoring" / "score" here is the team's own scoring.
        ("who leads in scoring on the lakers", "LAL"),
        ("what did lebron score on the lakers", "LAL"),
        ("highest game score on the lakers", "LAL"),
        # A total with the team, not a game against it.
        ("lebron has 2000 points on the lakers", "LAL"),
        # Bars that would be dropped after "against" stay as they were.
        ("jokic went for 30 on the heat", "MIA"),
        ("lebron had 30 and 10 on the warriors", "GSW"),
        ("who scored at least 30 on the lakers", "LAL"),
        ("who scored 30 points on the lakers bench", "LAL"),
        ("who scored 30 on the lakers roster", "LAL"),
        # His own team this season: "on the lakers" is not the opponent.
        ("lebron scored 30 points on the lakers", "LAL"),
        ("luka scored 40 on the lakers", "LAL"),
        # A team he has played for stays his team, with a season named too.
        ("lebron scored 30 on the lakers in 2024-25", "LAL"),
        ("lebron scored 30 on the lakers last season", "LAL"),
        ("lebron scored 40 on the lakers since 2020", "LAL"),
        ("who scored 30 on the lakers' bench", "LAL"),
        ("who scored 30 on the lakers squad", "LAL"),
    ],
)
def test_on_or_for_the_team_without_a_scoring_verb_is_the_team(query, team):
    kwargs = _kwargs(query)
    assert kwargs.get("team") == team
    assert not kwargs.get("opponent")


@pytest.mark.parametrize(
    "query",
    [
        # Not routed with "against" either: left as they were.
        "average points scored on the lakers",
        "points scored on the lakers per game",
        "did anyone score 40 on the lakers",
    ],
)
def test_wordings_left_alone(query):
    assert not _kwargs(query).get("opponent")


def test_a_named_opponent_keeps_on_the_team_as_the_team():
    kwargs = _kwargs("lebron scored 30 on the lakers against the celtics")
    assert (kwargs.get("team"), kwargs.get("opponent")) == ("LAL", "BOS")


def test_who_scored_on_the_team_lists_opponents_games():
    games = _games()
    expected = sorted(
        (row.player_name, row.game_id)
        for row in games[(games.pts >= 30) & (games.opponent_team_abbr == "LAL")].itertuples()
    )
    assert expected
    executed = execute_natural_query("who scored 30 on the lakers 2024-25")
    assert executed.result_status == "ok", executed.result_reason
    rows = next(iter(executed.to_dict()["sections"].values()))
    assert sorted((r["player_name"], r["game_id"]) for r in rows) == expected


def test_scored_on_the_road_is_not_a_team():
    kwargs = _kwargs("who scored 30 on the road")
    assert kwargs.get("away_only") and not kwargs.get("opponent") and not kwargs.get("team")
