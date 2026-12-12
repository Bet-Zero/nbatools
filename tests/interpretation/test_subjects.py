"""No game files. A tiny resolver keeps side, scope and label interpretation explicit."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import BOS, CHI, DAL, DEN, LAL, NYK, OKC, UTA
from nbatools.data.seasons import request_calendar
from nbatools.engine import PlayerGameRequest
from nbatools.interpretation import Clarification, Unsupported, translate

NAMES = {
    "lebron": 1,
    "lebron james": 1,
    "davis": 2,
    "anthony davis": 2,
    "reaves": 3,
    "luka doncic": 4,
    "luka": 4,
    "maxi kleber": 5,
    "tatum": 6,
    "jayson tatum": 6,
    "jokic": 7,
    "durant": 8,
    "kevin durant": 8,
}


def ask(text):
    with request_calendar(date(2026, 12, 12)):
        return translate(text, resolver=NAMES.get)


def test_paired_conditions_are_player_specific():
    for q in [
        "2025–26 Lakers games where LeBron James and Luka Dončić each scored at least 30",
        "LAL games with LeBron and Luka scoring 30+ points each in 2025–26",
        "Lakers games when both LeBron and Luka scored 30+ points in 2025–26",
        "Los Angeles Lakers games when LeBron scored at least 30 and Luka scored at least 30 points, 2025-26",
    ]:
        assert ask(q) == PlayerGameRequest(
            season="2025-26",
            season_type="Regular Season",
            subject="team",
            team_ids=[LAL],
            metric="pts",
            calculation="games",
            steps=[
                {"player_id": pid, "conditions": [{"stat": "pts", "min_value": 30}]}
                for pid in (1, 4)
            ],
        )
    multi = ask("Denver record when Jokić had at least 12 rebounds and 10+ assists")
    assert multi.team_ids == (DEN,)
    assert [s.stat for s in multi.steps[0].conditions] == ["reb", "ast"]
    event = ask("Denver record in Jokić triple-doubles in 2025-26")
    assert event.steps[0].conditions[0].stat == "triple_double"


@pytest.mark.parametrize(
    "words,state",
    [
        ("with Maxi Kleber", "with"),
        ("without Maxi Kleber", "without"),
        ("without Maxi Kleber playing", "without"),
        ("with Maxi Kleber not playing", "without"),
        ("when Maxi Kleber sits", "missed"),
        ("with Maxi Kleber out", "missed"),
        ("without Maxi Kleber while rostered", "missed"),
    ],
)
def test_team_presence(words, state):
    q = ask(f"Lakers record {words} in 2025-26")
    assert q.subject == "team" and q.team_ids == (LAL,) and q.group_by == "team"
    assert q.calculation == "record" and q.steps[0].player_id == 5 and q.steps[0].state == state


@pytest.mark.parametrize(
    "words,state",
    [
        ("with Davis and Reaves both out", "missed"),
        ("with Davis and Reaves missing", "missed"),
        ("with Davis and Reaves DNP", "without"),
        ("without Davis and Reaves", "without"),
    ],
)
def test_joint_absences(words, state):
    for who in ("Lakers record", "LeBron James stats"):
        q = ask(f"{who} {words}")
        assert [(s.player_id, s.state) for s in q.steps] == [(2, state), (3, state)]
        assert q.calculation == ("record" if q.subject == "team" else "average")
    mixed = ask("Lakers record with LeBron and without Luka")
    assert [(s.player_id, s.state) for s in mixed.steps] == [(1, "with"), (4, "without")]


def test_scope_can_restrict_both_sides_without_changing_subject():
    q = ask("Luka total points with 5+ assists for Dallas against Boston without teammate Davis")
    assert q.player_ids == (4,) and q.team_ids == (DAL,) and q.opponent_ids == (BOS,)
    assert q.steps[0].stat == "ast" and q.steps[1].player_id == 2
    union = ask("Lakers record vs Celtics and Knicks without opponent Jayson Tatum")
    assert union.opponent_ids == (BOS, NYK) and union.steps[0].side == "opponent"
    teammate = ask("LeBron stats without Anthony Davis as a teammate")
    assert teammate.player_ids == (1,) and teammate.steps[0].side == "team"
    opponent = ask("LeBron stats against Anthony Davis")
    assert opponent.steps[0].side == "opponent" and opponent.steps[0].state == "with"


def test_missed_games_and_explicit_home_games():
    q = ask("How many home games has LeBron missed this season?")
    assert q.subject == "team" and q.group_by == "all" and q.season == "2026-27"
    assert q.steps[0].venue == "home" and q.steps[1].state == "missed"
    assert q.calculation == "count"
    assert ask("Games LeBron missed").calculation == "games"


@pytest.mark.parametrize(
    "wording",
    [
        "30 point games without Davis",
        "games with Davis out and 30 points",
        "games with 30 points when Davis sits",
    ],
)
def test_player_game_threshold_and_absence_are_independent(wording):
    q = ask(f"LeBron James {wording}")
    bound = next(s for s in q.steps if hasattr(s, "stat"))
    assert bound.stat == "pts" and bound.min_value == 30 and bound.max_value is None
    assert len(q.steps) == 2 and q.player_ids == (1,) and q.calculation == "games"


def test_historical_franchise_and_opponent_scopes():
    for name in ("Seattle SuperSonics", "Thunder"):
        q = ask(f"{name} record without Kevin Durant in 2007-08")
        assert q.team_ids == (OKC,) and q.steps[0].player_id == 8
    q = ask("1996-97 Chicago playoff record against Utah")
    assert q.team_ids == (CHI,) and q.opponent_ids == (UTA,) and q.season_type == "Playoffs"
    with pytest.raises(Clarification):
        ask("Seattle SuperSonics record in 2024")


@pytest.mark.parametrize(
    "words",
    [
        "while injured",
        "on the court together",
        "because of an injury",
        "and not healthy",
        "with another planet",
    ],
)
def test_unverified_reason_is_not_an_absence(words):
    with pytest.raises((Unsupported, Clarification)):
        ask(f"Lakers record without Davis {words}")
