"""Unprompted language, its population and the exact structured path must agree."""

import pytest

from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, translate


def read(text):
    q = translate(text, resolver={"avery": 10, "lee": 2, "jay blue": 31}.get)
    assert Page(request=resolved_request(q)).request == q
    return q


@pytest.mark.parametrize(
    "words", ["his last 11 team games including absences", "the team's last 11 games"]
)
def test_schedule_never_silently_becomes_an_appearance_window(words):
    (stage,) = read(f"In 2024-25, what was Jay Blue's RPG over {words}?").stages
    assert stage.by == ("player", "team")
    assert (stage.window.clock, stage.window.mode, stage.window.size) == ("team", "last", 11)
    assert stage.measures == ("avg_reb",) and stage.player_ids == (31,)
    with pytest.raises((Clarification, Unsupported)):
        read("Avery PPG in the team's last 11 games before the road trip in 2024-25")


def test_boundaries_without_reordering():
    q = read(
        "How many points did Avery score before turning 22 in his first 50 career games from 2019-20 to 2020-21?"
    )
    (stage,) = q.stages
    assert stage.window.max_age == 21 and stage.window.reset == "career" and stage.window.size == 50
    assert stage.measures[0] == "total_pts" and stage.end_season == "2020-21"
    q = read("What was Avery's RPG after he reached 50 assists in 2025–26?")
    assert q.stages[0].having[0].column == "total_ast" and q.stages[0].having[0].value == 50
    assert q.stages[-1].boundary.op == "gt" and q.stages[-1].measures == ("avg_reb",)
    q = read("How often did Avery win in his last twelve games in 2025-26?")
    assert q.calculation == "rate" and q.metric == "win_pct" and q.steps[0].last == 12
    q = read("Give me Avery's last twelve wins in 2025-26")
    assert q.calculation == "games" and q.steps[0].wl == "W" and q.steps[1].last == 12


def test_league_average_means_one_pooled_population():
    q = read("What was the league average 3P% in 2024-25?")
    assert (q.metric, q.calculation, q.group_by, q.rank) == ("fg3_pct", "rate", "all", None)
    q = read("Show league average team points per game in wins in 2024-25")
    assert q.subject == "team" and q.group_by == "all" and q.steps[0].wl == "W"
    with pytest.raises((Clarification, Unsupported)):
        read("Show league average assists in wins with special weighting in 2024-25")


def test_contractions_shorthand_and_independent_predicates():
    line = read("What were Avery's numbers when Jay Blue didn't play in 2024-25?")
    assert line.steps[0].state == "without" and len(line.analysis.measures) > 7
    assert line.player_ids == (10,) and line.steps[0].player_id == 31
    q = read("Who hit the most 3s in 2024-25?")
    assert (q.metric, q.calculation, q.rank) == ("fg3m", "total", "desc")
    q = read("Which players scored 28 plus points or handed out 9 or more assists in 2025–26?")
    assert q.steps[0].op == "or" and [s.min_value for s in q.steps[0].conditions] == [28, 9]
    q = read("Avery and Jay Blue just in games against each other in 2024-25")
    assert q.stages[0].opposed and q.stages[0].player_ids == (10, 31)
    q = read("In 2025-26 how often did the winner make more threes than the loser?")
    assert q.matchup.denominator == "all" and q.matchup.stat == "fg3m"
