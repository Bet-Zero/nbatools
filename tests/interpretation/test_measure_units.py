"""Units belong to a measurement, including when two columns use the same box field."""

import json
from pathlib import Path

import pytest

from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret
from nbatools.interpretation.measures import PER_GAME, TERMS


def read(words):
    q, _ = interpret(words + " in 2025-26", resolver={"lee": 1, "blue": 2}.get)
    assert Page(request=resolved_request(q)).request == q
    return q


@pytest.mark.parametrize("phrase", ["APG", "ast/g", "assists per game", "average assists"])
def test_explicit_per_game_in_single_and_mixed_questions(phrase):
    q = read(f"Lee {phrase} without Blue in wins")
    assert (q.metric, q.calculation) == ("ast", "average")
    mixed = read(f"Lee total points and {phrase} without Blue in wins")
    assert mixed.analysis.measures == ("total_pts", "avg_ast")
    assert (mixed.metric, mixed.calculation) == ("pts", "total")
    assert mixed.steps == q.steps
    assert mixed.player_ids == (1,)
    assert any(getattr(s, "wl", None) == "W" for s in mixed.steps)
    assert any(getattr(s, "player_id", None) == 2 and s.state == "without" for s in mixed.steps)


@pytest.mark.parametrize(
    "phrase, keys",
    [
        ("PPG and total assists", ("avg_pts", "total_ast")),
        ("total points and points per game", ("total_pts", "avg_pts")),
        ("total points and assists", ("total_pts", "total_ast")),
        (
            "total points, APG, TS% and total rebounds",
            ("total_pts", "avg_ast", "ts_pct", "total_reb"),
        ),
        ("FG% and total assists and FTA/FGA", ("fg_pct", "total_ast", "fta_rate")),
        ("total threes made and 3PA/G and 3P%", ("total_fg3m", "avg_fg3a", "fg3_pct")),
        ("rebounds per game and total steals and FTR", ("avg_reb", "total_stl", "fta_rate")),
        ("total assists and average assists per game", ("total_ast", "avg_ast")),
        ("total PTS and effective field goal percentage", ("total_pts", "efg_pct")),
        ("points and total assists", ("avg_pts", "total_ast")),
    ],
)
def test_a_named_stat_line_can_mix_aggregations(phrase, keys):
    q = read(f"Show Lee {phrase} with and without Blue")
    assert q.analysis.measures == keys
    assert q.split_by_player == 2
    assert q.rank is None


@pytest.mark.parametrize(
    "phrase", ["total APG", "total FG%", "total assists per game", "total APG and PPG"]
)
def test_contradictory_units_still_need_clarification(phrase):
    with pytest.raises((Clarification, Unsupported)):
        read("Lee " + phrase)


def test_a_rank_by_abbreviation_cannot_silently_rank_the_total():
    q = read("Rank players by average points and total assists. Rank by APG")
    assert q.analysis.measures == ("avg_pts", "total_ast", "avg_ast")
    assert q.analysis.rank_by == "avg_ast"
    assert (
        read("Rank players by total assists and average assists. Rank by APG").analysis.rank_by
        == "avg_ast"
    )


def test_follow_up_vocabulary_matches_the_english_interpreter():
    vocabulary = json.loads(Path("frontend/src/api/measureWords.json").read_text())
    assert vocabulary == {"terms": TERMS, "perGame": PER_GAME}


def test_a_complete_sentence_and_spaced_ratio_preserve_each_unit():
    q = read("How many total points and assists per game did Lee have without Blue in wins?")
    assert q.analysis.measures == ("total_pts", "avg_ast")
    assert read("Lee total PTS, APG, 3PM/G and FTA / FGA").analysis.measures == (
        "total_pts",
        "avg_ast",
        "avg_fg3m",
        "fta_rate",
    )
