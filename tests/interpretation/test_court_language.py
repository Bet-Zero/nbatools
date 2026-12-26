"""Check the source grain without any retained events, rotations or lineup files."""

import pytest

from nbatools.data.identity.alignment import DEN
from nbatools.interpretation import Clarification, Unsupported, translate


def ask(words):
    return translate(words, resolver={"jalen brunson": 1, "edwards": 2, "gobert": 3}.get)


def test_matched_rotation_intervals_are_not_game_presence():
    q = ask("Jalen Brunson on/off plus-minus in game 0022500003")
    assert q.basis == "on_off" and q.player_ids == (1,) and q.groups == ("player",)
    assert q.metric == "plus_minus" and q.calculation == "total"
    assert q.game_ids == ("0022500003",) and q.season == "2025-26" and not q.steps
    q = ask("Jalen Brunson minutes on vs off court in games 0022500003 and 0022500622")
    assert q.basis == "on_off" and q.metric == "minutes" and len(q.game_ids) == 2
    assert ask("Knicks record with and without Jalen Brunson").basis == "game"


@pytest.mark.parametrize(
    "clause",
    ["when sharing the court with", "on the floor w/", "shared minutes with"],
)
def test_teammate_presence_never_answers_an_overlap_request(clause):
    with pytest.raises(Unsupported, match="overlapping rotations"):
        ask(f"Edwards points per game {clause} Gobert in 2025-26")


@pytest.mark.parametrize(
    ("question", "clock"),
    [
        ("How many minutes did Edwards and Gobert share the floor", "together"),
        ("Edwards minutes on the floor w/ Gobert", "together"),
        ("How long did Edwards play on the court without Gobert", "without"),
        ("Edwards and Gobert minutes together", "together"),
        ("Edwards shared minutes with Gobert", "together"),
        ("Edwards on court minutes w/o Gobert", "without"),
    ],
)
def test_explicit_teammate_clock(question, clock):
    q = ask(f"{question} in games 0022500003 and 0022500622?")
    assert q.player_ids == (2, 3) and q.court_minutes == clock
    assert q.basis == "on_off" and q.metric == "minutes" and q.calculation == "total"
    assert q.game_ids == ("0022500003", "0022500622")
    assert not q.steps and not q.split_by_player


def test_overlap_needs_explicit_evidence_and_measure():
    for question in (
        "Edwards minutes on the floor without Gobert in 2025-26",
        "Edwards points when sharing the court with Gobert in game 0022500003",
        "Edwards minutes together with Gobert in game 0022500003 after halftime",
        "Edwards and Edwards minutes together in game 0022500003",
    ):
        with pytest.raises((Unsupported, Clarification)):
            ask(question)
    assert ask("Edwards minutes without Gobert in 2025-26").basis == "game"


def test_clutch_requires_verified_game_ids_and_keeps_credited_units():
    q = ask("Denver clutch points in game ID 0022500726")
    assert q.basis == "clutch" and q.team_ids == (DEN,) and q.subject == "team"
    assert q.metric == "pts" and q.calculation == "total"
    q = ask("Highest FG% in the clutch in games 0022500003 and 0022500726")
    assert q.basis == "clutch" and q.metric == "fg_pct" and q.calculation == "rate"
    q = ask("How many clutch events did Denver have in game 0022500726?")
    assert q.metric == "clutch_events" and q.calculation == "total" and q.basis == "clutch"


def test_lineup_members_are_a_set_and_minutes_belong_to_the_unit():
    q = ask("Top 5 five-player lineups by minutes in 2025–26")
    assert q.subject == "team" and q.groups == ("lineup",) and q.basis == "lineup"
    assert q.metric == "minutes" and q.calculation == "total" and q.limit == 5
    q = ask("Net rating of lineups with Gobert and Edwards, at least 200 minutes in 2025–26")
    assert q.basis == "lineup" and q.player_ids == (3, 2) and q.group_by == "lineup"
    assert q.metric == "net_rating" and q.calculation == "rate"
    assert q.steps[0].stat == "minutes" and q.steps[0].min_value == 200


@pytest.mark.parametrize(
    "text",
    [
        "Jalen Brunson on/off in 2025-26",
        "Top teams by clutch points in 2025-26",
        "Lineup minutes in game 0022500003",
        "Clutch lineup minutes in game 0022500003",
        "Lineups without Jalen Brunson by net rating",
    ],
)
def test_different_grains_cannot_be_substituted(text):
    with pytest.raises((Unsupported, Clarification)):
        ask(text)
