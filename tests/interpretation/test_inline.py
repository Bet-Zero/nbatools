"""Plain input and shorthand must yield the same ordered request, offline."""

import pytest

from nbatools.interpretation import interpret

people = {"maxey": 1, "tyrese maxey": 1, "embiid": 2, "joel embiid": 2, "davis": 3}


def ask(text):
    return interpret(text + " in 2025–26", resolver=people.get)[0]


@pytest.mark.parametrize(
    "words",
    [
        "Maxey PPG w/o Embiid",
        "What does Maxey average without Joel Embiid?",
        "Tyrese Maxey points per game when Embiid sits",
    ],
)
def test_direct_question(words):
    request = ask(words)
    assert request == ask("Maxey points per game without Embiid")
    assert request.season == "2025-26" and request.season_type == "Regular Season"
    assert request.player_ids == (1,) and request.metric == "pts"
    assert [(p.player_id, p.side, p.state) for p in request.steps] == [(2, "team", "without")]


def test_absence_and_opposition_stay_separate():
    assert ask("Davis APG w/ Maxey").steps[0].state == "with"
    assert ask("Davis assists per game without Maxey while rostered").steps[0].state == "missed"
    assert ask("Davis APG against Maxey").steps[0].side == "opponent"


def test_multiple_requested_measures_share_the_participation_filter():
    q = ask("Maxey APG and PPG without Embiid")
    assert q.analysis.measures == ("avg_ast", "avg_pts")
    assert q.steps[0].player_id == 2 and q.steps[0].state == "without"


def test_standard_line_and_analytical_limits():
    line = ask("Maxey stats")
    assert line.analysis.measures == (
        "avg_pts",
        "avg_reb",
        "avg_ast",
        "avg_stl",
        "avg_blk",
        "avg_tov",
        "fg_pct",
        "fg3_pct",
        "ft_pct",
    )
    board = ask("top ten PPG in wins")
    assert board.analysis.top == 10 and board.limit is None
    assert board.analysis.rank_by == "avg_pts" and board.steps[0].wl == "W"


def test_exact_sample_is_an_aggregate_condition():
    q = ask(
        "Which players averaged at least 25 points, 7 rebounds and 7 assists in exactly fifty regular season games"
    )
    assert [(t.column, t.op, t.value) for t in q.analysis.having] == [
        ("avg_pts", "ge", 25),
        ("avg_reb", "ge", 7),
        ("avg_ast", "ge", 7),
        ("games", "eq", 50),
    ]
    assert q.analysis.rank_by == "avg_pts" and not q.analysis.minimums
    assert not q.steps
