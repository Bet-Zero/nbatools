"""Chronology, credit integrity and shot selection without relying on live scores."""

from types import SimpleNamespace

import pandas as pd
import pytest

from nbatools.data.action_state import (
    add_event_points,
    clutch_mask,
    filter_clutch_events,
    select_clutch,
)
from nbatools.data.shots import select_shots, verify_scoring


def sequence(*rows, game="A"):
    # The action identity can arrive out of order. The source order must be unique.
    data = pd.DataFrame(
        rows,
        columns=["period", "clock_seconds_remaining", "score_home", "score_away", "action_type"],
    )
    data["game_id"] = game
    data["source_order_number"] = range(1, len(rows) + 1)
    data["action_number"] = range(len(rows), 0, -1)
    return data


@pytest.mark.parametrize("margin", [-8, -7, -6, -5, -4, 0, 4, 5, 6, 7, 8])
@pytest.mark.parametrize("away", [False, True])
@pytest.mark.parametrize("seconds", [300.01, 300, 120, 0])
def test_result_cannot_choose_attempt(margin, away, seconds):
    for made in (False, True):
        scores = [100 + margin, 100]
        after = scores.copy()
        after[int(away)] += 3 * made
        frame = sequence((4, 301, *scores, "timeout"), (4, seconds, *after, "3pt")).iloc[::-1]
        expected = seconds <= 300 and abs(margin) <= 5
        assert bool(clutch_mask(frame).iloc[0]) == expected
        selected = filter_clutch_events(frame)
        assert len(selected) == int(expected)
        if expected:
            assert selected.pts.item() == 3 * made
            assert selected.before_score_home.item() - selected.before_score_away.item() == margin


def test_equal_clock_free_throws_and_field_goals_share_full_stream():
    frame = sequence(
        (4, 301, 100, 96, "timeout"),
        (4, 300, 101, 96, "freethrow"),
        (4, 300, 102, 96, "freethrow"),
        (4, 300, 102, 96, "freethrow"),
        (4, 300, 102, 99, "3pt"),
        (4, 300, 102, 99, "rebound"),
        (4, 295, 104, 99, "2pt"),
        (4, 0, 105, 99, "freethrow"),
    )
    ordered = add_event_points(frame.sample(frac=1, random_state=82))
    selected = ordered[select_clutch(ordered)]
    assert selected.source_order_number.tolist() == [2, 3, 6, 7, 8]
    assert selected.pts.tolist() == [1, 1, 0, 2, 1]
    shots = ordered[ordered.action_type.isin(["2pt", "3pt"])]
    scope = SimpleNamespace(clutch=True, zone=None, assisted_by=None, period="Q4")
    assert select_shots(shots, scope, by_passer=False).source_order_number.tolist() == [7]
    with pytest.raises(ValueError, match="full timeline"):
        select_shots(frame.iloc[[4, 6]], scope, by_passer=False)


def test_period_clock_resets_and_overtime_carry_only_the_same_games_score():
    timeline = sequence(
        (3, 0, 90, 90, "period"),
        (4, 720, 90, 90, "period"),
        (4, 0, 90, 90, "period"),
        (5, 300, 90, 90, "substitution"),
        (5, 300, 91, 90, "freethrow"),
        (5, 0, 91, 91, "freethrow"),
        (6, 300, 94, 91, "3pt"),
    )
    other = sequence((4, 310, 100, 110, "timeout"), (4, 3, 103, 110, "3pt"), game="B")
    selected = filter_clutch_events(pd.concat([timeline, other], ignore_index=True).iloc[::-1])
    assert selected.game_id.unique().tolist() == ["A"]
    assert selected.period.tolist() == [4, 5, 5, 5, 6]
    assert selected.pts.tolist() == [0, 0, 1, 1, 3]
    fragment = pd.concat([timeline, other.tail(1)], ignore_index=True)
    assert pd.isna(clutch_mask(fragment).iloc[-1])
    with pytest.raises(ValueError, match="immediately before"):
        filter_clutch_events(fragment)


@pytest.mark.parametrize(
    "column,value",
    [
        ("score_home", 99),
        ("score_home", None),
        ("score_away", 101),
        ("score_home", 102),
        ("action_type", "timeout"),
        ("action_type", None),
        ("clock_seconds_remaining", -1),
        ("clock_seconds_remaining", 310),
        ("clock_seconds_remaining", None),
        ("period", None),
        ("period", 2),
        ("period", 6),
        ("source_order_number", 1),
        ("source_order_number", None),
        ("action_number", 2),
        ("action_number", None),
        ("action_number", -1),
        ("game_id", None),
    ],
)
def test_corrections_missing_scores_and_ambiguous_order_are_unsupported(column, value):
    data = sequence((4, 301, 100, 100, "timeout"), (4, 120, 103, 100, "3pt"))
    data.loc[1, column] = value
    with pytest.raises(ValueError):
        filter_clutch_events(data)


def test_original_free_throw_result_must_agree_with_change():
    frame = sequence(
        (4, 301, 100, 100, "timeout"), (4, 120, 101, 100, "freethrow"), game="0020000001"
    )
    frame = frame.assign(player_id=2, team_id=3, fga=False, clock=["PT05M01.00S", "PT02M00.00S"])
    raw = pd.DataFrame(
        dict(
            gameId=frame.game_id,
            actionNumber=frame.action_number,
            orderNumber=frame.source_order_number,
            period=4,
            teamId=3,
            personId=2,
            actionType=frame.action_type,
            clock=frame.clock,
            scoreHome=frame.score_home,
            scoreAway=100,
            isFieldGoal=0,
            shotResult=["", "Missed"],
        )
    )
    with pytest.raises(ValueError, match="Scoring delta"):
        verify_scoring(add_event_points(frame), raw)
    raw.loc[1, "shotResult"] = "Made"
    assert len(verify_scoring(add_event_points(frame), raw)) == 2
