"""Opponent lines without "and" (2026-12-09).

"Lakers allowed 110 points 45 rebounds" read the rebounds as the Lakers' own
(and dropped the points); "conceded" and "surrendered" read the whole line as
the Lakers' own even with "and". They now read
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
        ("lakers surrender 110 points 45 rebounds", (110, 45)),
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
    # "110 points 3 times" read 11 points. (Which side the 110 belongs to is
    # a separate, older gap: it reads as the Lakers' own, as on main.)
    kwargs = parse_query("lakers allowed 110 points 3 times")["route_kwargs"]
    assert kwargs.get("min_value") != 11.0


@pytest.mark.parametrize(
    "query,stat",
    [
        # A player's own points, and "3 point percentage", are not the
        # opponents' points.
        ("lebron against opponents 30 points", "pts"),
        ("lakers opponents 3 point percentage", "fg3_pct"),
    ],
)
def test_opponents_wordings_keep_their_stat(query, stat):
    assert parse_query(query)["route_kwargs"]["stat"] == stat


def test_trailing_cap_does_not_bind_only_the_last_item():
    # "100 points 40 rebounds or fewer" read opponent_pts >= 100 and
    # opponent_reb <= 40; the space-joined list is not read with a trailing cap.
    kwargs = parse_query("lakers allowed 100 points 40 rebounds or fewer")["route_kwargs"]
    assert not kwargs.get("conditions")
