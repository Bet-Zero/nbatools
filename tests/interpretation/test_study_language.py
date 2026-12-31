"""No roster files or lookup are needed for aggregate analysis questions."""

import pytest

from nbatools.engine import StudyRequest
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret


def ask(text):
    query, _ = interpret(text, resolver=lambda _: pytest.fail("unexpected player lookup"))
    assert isinstance(query, StudyRequest)
    assert Page.model_validate(dict(request=resolved_request(query))).request == query
    return query.stages


@pytest.mark.parametrize(
    "stat,field",
    [("assists per game", "avg_ast"), ("PPG", "avg_pts"), ("free throw rate", "fta_rate")],
)
def test_playoff_gain(stat, field):
    a, b, c = ask(
        f"Top 6 increases in {stat} from regular season to playoffs in 2020-21 through 2023-24 minimum 40 regular season games and 8 playoff games without a drop in 3P%"
    )
    assert a.season_type == "Regular Season" and b.season_type == "Playoffs"
    assert a.minimums[0].minimum == 40 and b.minimums[0].minimum == 8
    assert a.by == b.by == c.on == ("player", "season")
    assert c.compute[0].args == ("post." + field, "regular." + field)
    assert c.having[1].value == "regular.fg3_pct" and c.rank.top == 6


@pytest.mark.parametrize(
    "question,answer",
    [
        ("Who averaged a triple-double in 2023-24 minimum 20 games?", "categories"),
        ("Top 10 players by share of team points in wins in 2023-24", "share"),
        ("Top 4 gains in assists per game from away to home in 2023-24 minimum 5 games", "gain"),
        ("Top 3 gains in points per game from 2021-22 to 2023-24 minimum 10 games", "gain"),
        ("Most consistent scorers by standard deviation in 2024-25", "sd_pts"),
        ("Top 4 assists per 36 minutes in 2024-25", "scaled"),
        ("Median rebounds in wins in 2023-24", "median_reb"),
        ("Top 5 points per game above league average in 2024-25", "delta"),
        ("Top 3 points per game vs personal baseline in wins in 2023-24", "delta"),
        ("Rebounds per game percentiles per team in 2024-25", "avg_reb"),
    ],
)
def test_independent_math_syntax(question, answer):
    assert ask(question)[-1].rank.column == answer


def test_grid_and_head_to_head():
    q = ask("Assists per game by rest advantage and outcome with subtotals in 2023-24")[0]
    assert q.grid and q.bands[0].stat == "rest_advantage" and q.by == ("player", "outcome")
    question = "Compare Max West and John Near head to head in 2023-24"
    q, _ = interpret(question, resolver={"max west": 52, "john near": 17}.get)
    assert q.stages[0].opposed and q.stages[0].player_ids == (52, 17)


@pytest.mark.parametrize(
    "words",
    [
        "Top 10 players by share of team points in 2023-24 only on Tuesdays",
        "Top 4 gains in rebounds from home to away in 2022-23 on national TV two hours after lunch",
        "Top 4 gains in assists from 2022-23 to 2021-22 in 2017-18",
        "Top 3 PPG vs personal baseline in 2023-24",
    ],
)
def test_never_drop_meaning(words):
    with pytest.raises((Clarification, Unsupported)):
        interpret(words, resolver=lambda _: None)


@pytest.mark.parametrize(
    "text, mode, size, clock",
    [
        (
            "Points in Lou Lee's first 100 career appearances before age 21 from 2020-21 through 2021-22",
            "first",
            100,
            "appearance",
        ),
        ("Assists in Lou Lee's last 9 team games in 2024-25", "last", 9, "team"),
        ("Rebounds in Lou Lee's first 30 calendar days in 2022-23", "first", 30, "calendar"),
        ("Running points for Lou Lee in 2023-24", "running", None, "appearance"),
        ("When did Lou Lee reach 1000 points in 2023-24?", "running", None, "appearance"),
        (
            "Assists per game for Lou Lee after reaching 300 rebounds in 2023-24",
            "running",
            None,
            "appearance",
        ),
    ],
)
def test_named_history(text, mode, size, clock):
    q, _ = interpret(text, resolver={"lou lee": 72}.get)
    stage = q.stages[0]
    w = stage.window
    assert stage.player_ids == (72,) and (w.mode, w.size, w.clock) == (mode, size, clock)
    assert Page.model_validate(dict(request=resolved_request(q))).request == q
    if "career" in text:
        assert w.max_age == 20 and w.reset == "career"
    if "after" in text:
        assert len(q.stages) == 3 and stage.having[0].column == "total_reb"
        assert q.stages[2].boundary.op == "gt" and q.stages[2].boundary.column == "reached"


def test_stretches_and_moves():
    s = ask("Each player's best 7-game scoring stretch with a maximum gap of 5 days in 2023-24")[0]
    assert s.window.mode == "rolling" and s.window.size == 7 and s.window.max_gap == 5
    assert s.rank.within == ("player",) and s.rank.top == 1
    a, b, c = ask(
        "Compare assists per game in the last 8 appearances before each team change with the first 12 after in 2022-23"
    )
    assert a.window.mode == "before_move" and a.window.size == 8
    assert b.window.mode == "after_move" and b.window.size == 12
    assert c.on == ("player", "move") and c.compute[0].args == ("after.avg_ast", "before.avg_ast")


def test_hyphenated_rating_cutoff_keeps_the_same_opponent_pool():
    question = "Lou Lee PPG against top 10 defenses 2025-26"
    lookup = {"lou lee": 72}.get
    expected = interpret(question, resolver=lookup)
    for cutoff in ("top-10", "top‑10", "top-ten"):
        assert interpret(question.replace("top 10", cutoff), resolver=lookup) == expected
    with pytest.raises((Clarification, Unsupported)):
        interpret(question.replace("top 10", "top -10"), resolver=lookup)


@pytest.mark.parametrize(
    "direction,type_,score,order",
    [
        ("top", "defenses", "def_rating", "asc"),
        ("bottom", "defenses", "def_rating", "desc"),
        ("top", "offenses", "off_rating", "desc"),
    ],
)
def test_same_season_conditions(direction, type_, score, order):
    question = (
        f"Which players averaged 25+ points and 7+ assists against {direction} 6 {type_} "
        "in at least 3 seasons from 2017-18 through 2023-24 minimum 8 games per season?"
    )
    a, b, c = ask(question)
    assert ask(question.replace(f"{direction} 6", f"{direction}-6")) == (a, b, c)
    assert a.rank.within == ("season",) and a.rank.column == score and a.rank.order == order
    assert a.rank.top == 6 and b.member.on == dict(season="season", opponent="team")
    assert b.minimums[0].by == ("player", "season") and b.minimums[0].minimum == 8
    assert [(r.column, r.value) for r in b.having] == [("avg_pts", 25), ("avg_ast", 7)]
    assert c.metrics[0].op == "distinct" and c.metrics[0].column == "season"
    assert c.having[0].value == 3
