"""Opponent lines without "and" (2026-12-09).

"Lakers allowed 110 points 45 rebounds" read the rebounds as the Lakers' own
(and dropped the points); "conceded", "surrendered" and "Lakers opponents 120
points" read the whole line as the Lakers' own even with "and". They now read
as the opponents' line, as "allowed 110 points and 45 rebounds" does.
Expected counts come from the fixture with pandas.
"""

import pytest

from nbatools.commands.natural_query import parse_query
from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _with_opponent(team: str):
    games = data_read_csv("raw/team_game_stats/2025-26_regular_season.csv")
    own = games[games["team_abbr"] == team]
    opp = games[games["team_abbr"] != team][["game_id", "pts", "reb"]].rename(
        columns={"pts": "opp_pts", "reb": "opp_reb"}
    )
    return own.merge(opp, on="game_id")


def _conditions(query: str):
    kwargs = parse_query(query)["route_kwargs"]
    return [(c["stat"], c.get("min_value"), c.get("max_value")) for c in kwargs["conditions"]]


@pytest.mark.parametrize(
    "query,floors",
    [
        ("lakers allowed 110 points 45 rebounds", (110, 45)),
        ("lakers gave up 110 points 45 rebounds", (110, 45)),
        ("lakers conceded 120 points 50 rebounds", (120, 50)),
        ("lakers conceded 120 points and 50 rebounds", (120, 50)),
        ("lakers surrendered 110 points and 45 rebounds", (110, 45)),
        ("lakers opponents 120 points 50 rebounds", (120, 50)),
        ("lakers opponents 120 points and 50 rebounds", (120, 50)),
        ("lakers record when allowing 110 points 45 rebounds", (110, 45)),
    ],
)
def test_reads_the_opponents_line(query, floors):
    pts, reb = floors
    assert _conditions(query) == [
        ("opponent_pts", float(pts), None),
        ("opponent_reb", float(reb), None),
    ]


def test_allowed_space_list_rows():
    games = _with_opponent("LAL")
    expected = int(((games["opp_pts"] >= 110) & (games["opp_reb"] >= 45)).sum())
    result = execute_natural_query("lakers allowed 110 points 45 rebounds")
    rows = result.result.to_dict()["sections"].get("finder", []) if expected else []
    assert len(rows) == expected


def test_held_to_space_list_rows():
    games = _with_opponent("LAL")
    expected = int(((games["opp_pts"] <= 100) & (games["opp_reb"] <= 40)).sum())
    result = execute_natural_query("lakers held teams to 100 points 40 rebounds")
    assert result.result_status == "ok", result.result_reason
    assert len(result.result.to_dict()["sections"]["finder"]) == expected


def test_a_count_after_the_points_is_not_split():
    # "110 points 3 times" read 11 points.
    kwargs = parse_query("lakers allowed 110 points 3 times")["route_kwargs"]
    assert kwargs.get("min_value") == 110.0
