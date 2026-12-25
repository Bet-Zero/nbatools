"""Scorer semantics independent of a particular game, date, team or archive."""

from copy import deepcopy

import pandas as pd
import pytest

from nbatools.pipeline.player_game_availability_espn import _abbr
from tools.recovery_box import SIDES, score_credit
from tools.recovery_rules import TURNOVERS, foul_matches, free_throw, stopped_clock, verify_trips


def event(number, kind, subtype, team, player, label=""):
    return dict(
        actionId=number,
        actionNumber=number * 2,
        period=1,
        clock="PT06M00S",
        teamId=team,
        personId=player,
        actionType=kind,
        subType=subtype,
        description=label,
    )


def test_labels_preserve_basketball_meaning():
    assert _abbr("UTAH") == "UTA"
    assert TURNOVERS["Traveling"] == "Traveling"
    assert TURNOVERS["Lost Ball"] != TURNOVERS["Bad Pass"]
    assert foul_matches("Offensive", "Offensive Charge")
    assert foul_matches("Offensive Charge", "Offensive Charge")
    assert not foul_matches("Technical", "Offensive Charge")
    assert not foul_matches("Loose Ball", "Personal Foul")


def test_consecutive_technicals_require_identical_lineups_and_one_attempt_each():
    rows = [
        event(1, "Foul", "Technical", 2, 21),
        event(2, "Ejection", "Second Technical", 2, 21),
        event(3, "Foul", "Technical", 2, 22),
        event(4, "Free Throw", "Free Throw Technical", 1, 11),
        event(5, "Free Throw", "Free Throw Technical", 1, 11),
    ]
    assert [free_throw(rows, r)[0] for r in rows[-2:]] == [rows[0], rows[2]]
    for damage in ("missing", "substitution", "wrong-side"):
        altered = deepcopy(rows)
        if damage == "missing":
            altered.pop()
        elif damage == "substitution":
            altered[1]["actionType"] = "Substitution"
        else:
            altered[0]["teamId"] = 1
        with pytest.raises(ValueError, match="Ambiguous"):
            free_throw(altered, altered[-1])


def test_opposing_trip_tech_and_cancelled_final_attempt_are_distinct():
    rows = [
        event(1, "Foul", "Shooting", 2, 21),
        event(2, "Free Throw", "Free Throw 1 of 2", 1, 11, "MISS One"),
        event(3, "Rebound", "Normal Rebound", 0, 1),
        event(4, "Foul", "Delay Technical", 0, 1),
        event(5, "Free Throw", "Free Throw 1 of 1", 2, 22),
        event(6, "Free Throw", "Free Throw 2 of 2", 1, 11),
    ]
    assert free_throw(rows, rows[-1]) == (rows[0], 2, 2)
    assert free_throw(rows, rows[4]) == (rows[3], 1, 1)
    assert stopped_clock(rows, rows[1])
    rows[-1]["description"] = "MISS Two"
    assert not stopped_clock(rows, rows[-1])
    tries = {1: [(rows[1], 1, 2)]}
    with pytest.raises(ValueError, match="Broken"):
        verify_trips(rows, tries)
    cancelled = rows[:3] + [event(4, "Turnover", "Lane Violation", 1, 13)]
    verify_trips(cancelled, tries)
    for key, value in [("teamId", 2), ("subType", "Bad Pass"), ("clock", "PT05M59S")]:
        damaged = deepcopy(cancelled)
        damaged[-1][key] = value
        with pytest.raises(ValueError, match="Broken"):
            verify_trips(damaged, tries)


def credit_fixture(technical):
    # Six players per side, starters 1-5. Both reserves enter at 6:00.
    box, facts, logs = {}, dict(periods=[1], lines={}, roster={}, credits=[]), []
    for t, side in enumerate(SIDES, 1):
        roster = box[side] = dict(teamId=t, players=[])
        facts["roster"][t] = set()
        for i, name in enumerate(("One", "Two", "Three", "Four", "Five", "Six"), 1):
            pid = t * 10 + i
            mins = 6 if i in (1, 6) else 12
            # At the foul the home five get +1. When the opposing team
            # scores a penalty during the trip the live box nets both out.
            pm = (1 if t == 1 else -1) if i < 6 and technical else 0
            roster["players"].append(
                dict(
                    personId=pid,
                    firstName="Test",
                    familyName=name,
                    position="G" if i < 6 else "",
                    statistics=dict(minutes=f"{mins}:00", plusMinusPoints=pm),
                )
            )
            facts["lines"][pid] = {"FTM": int(pid in ([16] if technical else [12, 26]))}
            facts["roster"][t].add(pid)
            logs.append(
                dict(
                    TEAM_ID=t,
                    PLAYER_ID=pid,
                    MIN=mins,
                    PLUS_MINUS=pm,
                    FTM=0 if not technical else facts["lines"][pid]["FTM"],
                )
            )
    rows = []

    def append(*args):
        rows.append(event(len(rows) + 1, *args))

    if technical:
        append("Foul", "Technical", 0, 999)
    else:
        append("Foul", "Shooting", 2, 21)
        append("Free Throw", "Free Throw 1 of 2", 1, 12, "MISS One")
        append("Rebound", "Normal Rebound", 0, 1)
    for t in (1, 2):
        append("Substitution", "", t, 10 * t + 1, "SUB: Six FOR One")
    if technical:
        append("Free Throw", "Free Throw Technical", 1, 16)
    else:
        append("Foul", "Delay Technical", 0, 1)
        append("Free Throw", "Free Throw 1 of 1", 2, 26)
        append("Free Throw", "Free Throw 2 of 2", 1, 12)
    append("period", "end", 0, 0)
    rows[-1]["clock"] = "PT00M00S"
    return box, rows, facts, pd.DataFrame(logs).set_index(["TEAM_ID", "PLAYER_ID"])


def test_superseding_technical_credit_requires_both_complete_fives():
    box, rows, facts, players = credit_fixture(True)
    score_credit(box, rows, facts, players)
    original = facts["score_credit"]
    assert original["basis"] == "foul"
    players.at[(1, 16), "PLUS_MINUS"] = 1
    players.at[(1, 11), "PLUS_MINUS"] = 0
    with pytest.raises(ValueError, match="Unexplained"):
        score_credit(box, rows, facts, players, previous=original)
    players.at[(2, 26), "PLUS_MINUS"] = -1
    players.at[(2, 21), "PLUS_MINUS"] = 0
    with pytest.raises(ValueError, match="Conflicting"):
        score_credit(box, rows, facts, players)
    score_credit(box, rows, facts, players, previous=original)
    assert facts["score_credit"]["basis"] == "throw"
    assert facts["lines"][16]["PLUS_MINUS"] == 1


def test_interrupted_trip_requires_actual_shooters_and_whole_alternate_box():
    box, rows, facts, players = credit_fixture(False)
    split = {1: (26, 1)}
    with pytest.raises(ValueError, match="full box"):
        score_credit(box, rows, facts, players, split=split)
    other = {
        p: dict(
            FTM=int(p in (12, 26)),
            MIN=6 if p % 10 in (1, 6) else 12,
            PLUS_MINUS={11: 1, 16: -1, 21: -1, 26: 1}.get(p, 0),
        )
        for p in facts["lines"]
    }
    with pytest.raises(ValueError, match="Split credit"):
        score_credit(box, rows, facts, players, split={1: (23, 1)}, alternate=other)
    with pytest.raises(ValueError, match="full box"):
        score_credit(
            box, rows, facts, players, split=split, alternate={**other, 23: dict(other[23], FTM=1)}
        )
    score_credit(box, rows, facts, players, split=split, alternate=other)
    assert facts["score_credit"]["cause"] == "interrupted_trip"
    assert facts["lines"] == other
