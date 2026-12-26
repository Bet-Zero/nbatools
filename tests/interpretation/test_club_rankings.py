"""A team can identify the players, the ranked subject or the opposing side."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import BOS, CHI, DAL, DEN, GSW, MIL, NYK, PHI
from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret
from nbatools.interpretation.followup import refine

PEOPLE = {"miles": 1, "taylor": 2, "travis best": 3, "best": 3}


def ask(question):
    with request_calendar(date(2026, 12, 25)):
        request, _ = interpret(question, resolver=PEOPLE.get)
    assert Page(request=resolved_request(request)).request == request
    return request


@pytest.mark.parametrize(
    "question,club,metric,mode,limit",
    [
        ("Top five Bulls scorers 1997-98", CHI, "pts", "average", 5),
        ("Dallas assists leaders 2010-11", DAL, "ast", "average", None),
        ("Boston leaders in rebounds in 2007-08", BOS, "reb", "average", None),
        ("Knicks scoring leaders 2025-26", NYK, "pts", "average", None),
        ("Best free throw shooters for the Bucks 2018-19", MIL, "ft_pct", "rate", None),
        ("Denver's leading rebounder in 2025-26", DEN, "reb", "average", 1),
        ("Which Warrior made the most threes in 2015-16?", GSW, "fg3m", "total", None),
        ("Top 3 Bulls in total steals 2001-02", CHI, "stl", "total", 3),
        ("Celtics bench scoring leaders 2025-26", BOS, "pts", "average", None),
        ("Celtics bench leaders in total points 2025-26", BOS, "pts", "total", None),
    ],
)
def test_club_bounds_the_player_sample(question, club, metric, mode, limit):
    q = ask(question)
    assert q.subject == q.group_by == "player" and not q.player_ids
    assert q.team_ids == (club,) and not q.opponent_ids
    assert (q.metric, q.calculation, q.rank, q.limit) == (metric, mode, "desc", limit)
    if limit:
        assert q.include_ties


def test_qualifications_belong_to_the_selected_appearances():
    q = ask("Top 3 Knicks in APG against Boston in 2024-25 min 2 games")
    assert q.subject == q.group_by == "player" and q.team_ids == (NYK,)
    assert q.opponent_ids == (BOS,) and q.minimum == 2
    assert (q.metric, q.calculation, q.limit) == ("ast", "average", 3)
    changed, _ = refine(q, "Against the Bulls")
    playoffs, _ = refine(changed, "In the playoffs")
    assert playoffs == q.model_copy(update={"opponent_ids": (CHI,), "season_type": "Playoffs"})
    shooters = ask("Best three point shooters on the Warriors 2025-26 min 100 attempts")
    assert shooters.team_ids == (GSW,) and shooters.subject == "player"
    assert (shooters.metric, shooters.calculation, shooters.min_attempts) == (
        "fg3_pct",
        "rate",
        100,
    )
    assert not shooters.steps and not shooters.player_ids
    assert ask("Travis Best assists for Chicago 2001-02").player_ids == (3,)


@pytest.mark.parametrize(
    "clause,state,side",
    [
        ("without Miles", "without", "team"),
        ("with Miles playing", "with", "team"),
        ("when Miles sat", "missed", "team"),
        ("against Miles", "with", "opponent"),
    ],
)
def test_participant_is_a_condition_on_the_whole_leaderboard(clause, state, side):
    q = ask(f"Sixers leading scorer {clause} 2024-25")
    assert q.subject == q.group_by == "player" and q.team_ids == (PHI,) and not q.player_ids
    assert q.calculation == "average" and q.limit == 1
    (step,) = q.steps
    assert (step.player_id, step.state, step.side) == (1, state, side)
    assert ask("Sixers record without Miles 2024-25").subject == "team"


def test_first_ranked_unit_is_distinct_from_a_game_filter():
    roster = ask("Top 3 Bucks in rebounds per game in road games 2024-25")
    games = ask("Top 3 Bucks road games by rebounds 2024-25")
    assert (roster.subject, roster.group_by, roster.calculation) == ("player", "player", "average")
    assert games.subject == "team" and games.groups == ("team", "game")
    assert games.calculation == "total" and games.limit == roster.limit == 3
    assert games.steps == roster.steps and games.steps[0].venue == "away"
    starters = ask("Top 3 Celtics starters in assists per game 2025-26")
    assert starters.group_by == "player" and starters.steps[0].value == "starter"
    collective = ask("Celtics starters assists per game 2025-26")
    assert collective.stages[-1].by == ("team",)


def test_the_league_and_a_single_club_have_different_peers():
    for question in ("Where did Dallas rank in scoring?", "Was Dallas top 5 in scoring?"):
        (standing,) = ask(question).stages
        assert standing.subject == "team" and not standing.team_ids
        assert standing.rank.focus_id == DAL and standing.rank.column == "avg_pts"
    league = ask("Top 4 teams in FG% against Dallas 2024-25")
    assert league.subject == league.group_by == "team" and not league.team_ids
    assert league.opponent_ids == (DAL,)
    assert ask("Denver three point percentage 2024-25").subject == "team"
    individual = ask("Highest FG% on the Nuggets min 100 attempts 2024-25")
    assert individual.subject == "player" and individual.team_ids == (DEN,)
    assert individual.min_attempts == 100


def test_missing_measures_and_explicitly_unsupported_conditions():
    with pytest.raises(Clarification, match="statistic"):
        ask("Top 4 Bulls without Taylor 2025-26")
    with pytest.raises(Clarification, match="percentage"):
        ask("Golden State three point leaders 2025-26")
    with pytest.raises(Unsupported, match="rotation"):
        ask("Bulls scoring leaders with Taylor off the court 2025-26")


def test_ambiguous_club_codes_keep_their_slots():
    from nbatools.data.identity.alignment import MIN, WAS

    q = ask("Top 3 MIN in PPG vs WAS min 2 games 2023-24")
    assert q.team_ids == (MIN,) and q.opponent_ids == (WAS,)
    assert (q.limit, q.minimum, q.metric) == (3, 2, "pts")
    assert ask("Top 4 WAS scorers 2023-24").team_ids == (WAS,)
    assert ask("Who was the Bulls lead scorer 2023-24?").team_ids == (CHI,)
    assert ask("Knicks team leaders in assists 2025-26").subject == "player"
    assert ask("Team leaders in assists 2025-26").subject == "team"


def test_scoped_derived_measure_uses_the_same_qualified_rows_for_both_counts():
    (board,) = ask("Top 4 Nuggets in AST/TO vs Dallas 2024-25 minimum 2 games").stages
    assert board.team_ids == (DEN,) and board.opponent_ids == (DAL,)
    assert board.by == ("player",) and not board.player_ids
    assert board.minimums[0].minimum == 2 and board.minimums[0].by == ("player",)
    assert board.rank.top == 4 and board.rank.column == "ratio"
    assert board.compute[0].args == ("total_ast", "total_tov")
    (named,) = ask("Travis Best AST/TO in 2000-01").stages
    assert named.player_ids == (3,) and not named.rank
    (club,) = ask("Knicks assist to turnover ratio leaders without Miles 2024-25").stages
    assert club.team_ids == (NYK,) and club.steps[0].player_id == 1
    assert club.steps[0].state == "without" and club.rank.order == "desc"
