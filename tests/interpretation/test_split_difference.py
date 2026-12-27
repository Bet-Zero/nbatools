"""Direction is a property of a resolved teammate split, independent of row order."""

import pytest
from pydantic import ValidationError

from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret
from nbatools.interpretation.followup import refine

PEOPLE = {"tyrese maxey": 1, "maxey": 1, "joel embiid": 2, "embiid": 2, "lee": 3, "blue": 4}
WITH = "with_minus_without"
WITHOUT = "without_minus_with"


def ask(text):
    def resolve(name):
        assert "how much more" not in name and name != "much"
        return PEOPLE.get(name)

    return interpret(text, resolver=resolve)[0]


def change(request, words):
    return refine(request, words, resolver=PEOPLE.get)[0]


@pytest.mark.parametrize(
    ("first", "second", "direction"), [("with", "without", WITH), ("without", "with", WITHOUT)]
)
def test_directed_comparison_changes_only_the_explicit_intent(first, second, direction):
    ordinary = ask("Maxey PPG w/ & w/o Embiid in 2025-26 regular season wins")
    assert "split_difference" not in ordinary.model_dump()
    assert ordinary.player_ids == (1,) and ordinary.split_by_player == 2
    assert ordinary.steps[0].wl == "W"
    for text in (
        f"How many more points per game did Tyrese Maxey average {first} Joel Embiid "
        f"than {second} him in 2025–26 regular-season wins?",
        f"How much more did Maxey average {first} Embiid in 2025-26 wins?",
        f"Maxey PPG {first} minus {second} Embiid 2025-26 wins",
        f"Maxey PPG {first} Embiid minus {second} him 2025-26 wins",
        f"Maxey PPG {first} Embiid - {second} him 2025-26 wins",
        f"How much more did Maxey average {first} than {second} Embiid 2025-26 wins?",
        f"Maxey PPG {first} − {second} Embiid in wins 2025-26",
    ):
        q = ask(text)
        assert resolved_request(q) == resolved_request(ordinary) | {"split_difference": direction}
        assert Page(request=resolved_request(q)).request == q
    assert change(ordinary, f"How much more {first} him?") == q
    assert change(q, "with and without him") == ordinary
    assert change(q, "with Embiid vs without him") == ordinary
    assert change(q, "with/without him") == ordinary
    assert change(q, "Compare with and without Embiid") == ordinary
    single = ask(f"Maxey PPG in 2025-26 wins {first} Embiid")
    assert change(q, f"Only {first} him") == single
    assert "split_difference" not in resolved_request(single) and not single.split_by_player


def test_units_scope_and_order_survive_local_edits():
    q = ask("Lee APG w/o - w/ Blue in his last 8 wins 2024-25")
    assert q.player_ids == (3,) and q.split_by_player == 4 and q.split_difference == WITHOUT
    assert q.metric == "ast" and q.calculation == "average"
    assert resolved_request(q)["steps"] == [{"wl": "W"}, {"last": 8}]
    edited = change(change(q, "What about rebounds per game?"), "In losses instead")
    assert resolved_request(edited) == resolved_request(q) | {
        "metric": "reb",
        "steps": [{"wl": "L"}, {"last": 8}],
    }
    assert change(edited, "How much more with Blue?").split_difference == WITH
    total = ask("How many more assists did Lee have with Blue than without him 2024-25")
    assert total.calculation == "total" and total.metric == "ast"
    assert change(total, "points instead").calculation == "total"
    assert change(total, "PPG").calculation == "average"
    shots = change(q, "FG%")
    assert shots.metric == "fg_pct" and shots.calculation == "rate"
    assert shots.split_difference == WITHOUT
    assert change(q, "usage rate").metric == "usg_pct"
    assert change(q, "game score").split_difference == WITHOUT
    line = Page(
        request=resolved_request(q) | {"analysis": {"version": "1", "measures": ["avg_ast"]}}
    ).request
    changed = change(line, "PPG instead")
    assert changed.metric == "pts" and changed.analysis.measures == ("avg_pts",)
    assert changed.split_difference == WITHOUT
    assert changed.steps == line.steps


@pytest.mark.parametrize(
    "question",
    [
        "How much more?",
        "How much more did Lee average with and without Blue 2024-25?",
        "How many more assists did Lee average with Blue than without Maxey 2024-25?",
        "How much more did Lee average with Lee 2024-25?",
        "How much more did Lee average than Maxey 2024-25?",
        "How much more did Lee average with Blue vs Maxey 2024-25?",
        "How much more did Lee and Maxey average with Blue 2024-25?",
        "How much more PPG and APG with Blue for Lee 2024-25?",
        "How much more did Lee average with Blue on the court 2024-25?",
        "What percent more did Lee score with Blue than without him 2024-25?",
        "Lee first quarter points with minus without Blue 2024-25",
    ],
)
def test_do_not_guess_an_incompatible_comparison(question):
    with pytest.raises((Clarification, Unsupported)):
        ask(question)


def test_qualifications_and_conditions_are_not_reinterpreted_as_participants():
    q = ask("How much more did Lee average with Blue than without him with 5+ assists 2024-25")
    assert q.split_difference == WITH and q.steps[0].stat == "ast" and q.steps[0].min_value == 5
    shots = ask("Lee FG% with minus without Blue 2024-25 min 100 FGA")
    assert shots.min_attempts == 100 and shots.calculation == "rate"
    assert change(shots, "eFG%").min_attempts == 100
    with pytest.raises(Clarification):
        change(shots, "FT%")
    after = ask("Lee APG with minus without Blue in wins in his last 10 games 2024-25")
    assert resolved_request(change(after, "losses"))["steps"] == [{"last": 10}, {"wl": "L"}]
    for steps in ([{"last": 10}], [{"op": "not", "conditions": [{"wl": "W"}]}]):
        sample = Page(request=resolved_request(q) | {"steps": steps}).request
        with pytest.raises(Clarification):
            change(sample, "in losses")


def test_ambiguous_edits_leave_the_original_intact():
    q = ask("Lee PPG with minus without Blue 2024-25")
    original = resolved_request(q)
    for edit in (
        "How much more?",
        "by month",
        "PPG and APG",
        "total APG",
        "record",
        "without Embiid",
        "How much more with Maxey?",
        "how much more with and without him?",
    ):
        with pytest.raises(Clarification):
            change(q, edit)
    assert resolved_request(q) == original
    with pytest.raises(Unsupported, match="percent"):
        change(q, "How many percent more with him?")
    for prior in ("Lee APG without Blue", "Lee PPG and APG with and without Blue"):
        with pytest.raises(Clarification):
            change(ask(prior + " 2024-25"), "How much more with him?")


@pytest.mark.parametrize(
    "invalid",
    [
        {"split_difference": None},
        {"split_difference": True},
        {"split_difference": "absolute"},
        {"split_by_player": None},
        {"split_by_player": 3},
        {"player_ids": None},
        {"player_ids": [3, 1]},
        {"subject": "team", "group_by": "team", "player_ids": None},
        {"group_by": "all"},
        {"group_by": ["player", "venue"]},
        {"basis": "on_off"},
        {"period": "Q1"},
        {"calculation": "record"},
        {"calculation": "games"},
        {"calculation": "count"},
        {"metric": "win_pct", "calculation": "rate"},
        {"metric": "fg_pct", "calculation": "total"},
        {"calculation": "rate"},
        {"rank": "asc"},
        {"limit": 1},
        {"min_attempts": 10},
        {"steps": [{"op": "not", "conditions": [{"player_id": 4}]}]},
        {"analysis": {"version": "1", "measures": ["avg_pts", "avg_ast"]}},
        {"analysis": {"version": "1", "measures": ["total_pts"]}},
        {"answer_value": 1},
        {"card": "difference"},
    ],
)
def test_strict_structured_scope(invalid):
    request = dict(
        season="2024-25",
        season_type="Regular Season",
        player_ids=[3],
        metric="pts",
        calculation="average",
        split_by_player=4,
        split_difference=WITH,
    )
    with pytest.raises(ValidationError):
        Page(request=request | invalid)


@pytest.mark.parametrize("pair", ["without Blue vs with Blue", "with Blue versus without him"])
def test_unspecified_sign_offers_both_orders_without_guessing_from_versus(pair):
    with pytest.raises(Clarification, match="with minus without or without minus with"):
        ask(f"Lee APG difference {pair} in 2025-26")
