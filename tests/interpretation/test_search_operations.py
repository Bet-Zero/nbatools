"""Intent pairs that would otherwise produce plausible answers to different questions."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import BOS, CHI, DAL, DEN, GSW, LAL, NYK
from nbatools.data.seasons import request_calendar
from nbatools.interpretation import Clarification, Unsupported, translate
from nbatools.interpretation.followup import refine

PEOPLE = {
    "lebron james": 1,
    "luka": 2,
    "stephen curry": 3,
    "jokic": 4,
    "sga": 5,
    "travis best": 6,
    "best": 6,
    "kevin love": 7,
    "tatum": 8,
}


def ask(question):
    with request_calendar(date(2026, 12, 25)):
        return translate(question, resolver=PEOPLE.get)


@pytest.mark.parametrize(
    "question,required",
    [
        ("who averaged a double double", 2),
        ("Which players averaged a triple-double", 3),
        ("players averaging double doubles", 2),
        ("Who put up triple-double averages", 3),
    ],
)
def test_averaging_a_milestone_checks_category_means(question, required):
    (sample,) = ask(question + " in 2025-26 min 30 games").stages
    assert sample.by == ("player",) and sample.season == "2025-26"
    assert sample.minimums[0].minimum == 30
    assert sample.measures == ("avg_pts", "avg_reb", "avg_ast", "avg_stl", "avg_blk")
    (categories,) = sample.compute
    assert categories.op == "count_if"
    assert tuple(t.column for t in categories.tests) == sample.measures
    assert all((t.op, t.value) == ("ge", 10) for t in categories.tests)
    (test,) = sample.having
    assert (test.column, test.op, test.value) == (categories.id, "ge", required)


def test_milestone_preserves_scope_and_actor():
    sample, count = ask("How many players averaged a double-double in wins 2003-04").stages
    assert sample.steps[0].wl == "W" and sample.season == "2003-04"
    assert count.source == sample.name and not count.by
    assert (count.metrics[0].op, count.metrics[0].column) == ("distinct", "player")
    (sample,) = ask("Did Kevin Love average a double-double in the 2015-16 playoffs").stages
    assert sample.player_ids == (7,) and sample.season_type == "Playoffs"
    (home,) = ask("Who averaged double doubles at home against Boston 2025-26").stages
    assert home.opponent_ids == (BOS,) and home.steps[0].venue == "home"
    (member,) = ask("Who averaged a double double for the Celtics 2025-26").stages
    assert member.team_ids == (BOS,) and not member.opponent_ids
    with pytest.raises(Unsupported, match="category averages"):
        ask("Who averaged a double double in three straight games 2025-26")


def test_achievements_participants_games_and_rates_have_different_units():
    total = ask("How many triple doubles in 2025-26")
    assert total == ask("How many triple-doubles were there in the NBA in 2025-26?")
    assert total == ask("League total triple doubles 2025-26")
    assert (total.subject, total.group_by, total.metric, total.calculation) == (
        "player",
        "all",
        "triple_double",
        "total",
    )
    assert total.rank is None and not total.steps
    leader = ask("Who recorded the most triple doubles in 2025-26?")
    assert leader.groups == ("player",) and leader.rank == "desc"
    assert leader.metric == "triple_double" and leader.calculation == "total"
    team = ask("Which team had the most triple doubles 2025-26")
    assert team.subject == "player" and team.groups == ("team",) and team.rank == "desc"
    assert team.metric == "triple_double" and team.calculation == "total"
    people = ask("How many players recorded a triple double in 2025-26?")
    games = ask("How many games featured a triple double in 2025-26?")
    assert people.calculation == "distinct_players" and games.calculation == "distinct_games"
    assert people.steps == games.steps and people.steps[0].stat == "triple_double"
    assert people.steps[0].min_value == 1
    named = ask("How many double doubles did Jokic have 2025-26?")
    assert named.player_ids == (4,) and named.calculation == "total"
    rate = ask("How often did Jokic record a double double in wins 2025-26?")
    assert rate.player_ids == (4,) and rate.metric == "double_double"
    assert rate.calculation == "average"
    (won,) = rate.steps
    assert won.wl == "W"


@pytest.mark.parametrize(
    "question,team,opponent",
    [
        ("When did the Lakers play the Celtics", LAL, BOS),
        ("On which dates did the Celtics face the Lakers", BOS, LAL),
        ("What days did the Knicks and Bulls play each other", NYK, CHI),
        ("When did Chicago and New York meet", CHI, NYK),
    ],
)
def test_date_question_returns_only_the_meeting_logs(question, team, opponent):
    q = ask(question + " in 2025-26")
    assert (q.team_ids, q.opponent_ids, q.calculation) == ((team,), (opponent,), "games")
    assert q.subject == "team" and q.season == "2025-26"
    assert not q.rank and not q.steps


def test_date_window_applies_to_the_meetings_and_when_can_also_mean_a_predicate():
    q = ask("When did Denver and Dallas last meet in 2025-26?")
    other, recent = q.steps
    assert q.team_ids == (DEN,) and q.calculation == "games"
    assert other.side == "opponent" and other.ids == (DAL,) and recent.last == 1
    loss = ask("When did the Bulls lose to Boston in 2024-25?")
    assert loss.opponent_ids == (BOS,) and loss.steps[0].wl == "L"
    games = ask("When did Luka score 40+ in 2025-26?")
    assert games.calculation == "games" and games.steps[0].min_value == 40
    record = ask("Lakers record when LeBron James scores 30+ in 2025-26")
    assert record.calculation == "record" and record.steps[0].player_id == 1


def test_team_history_counts_distinct_franchises_in_covered_appearances():
    clubs, count = ask("How many teams has LeBron James played for").stages
    assert (clubs.season, clubs.end_season) == ("1996-97", "2026-27")
    assert clubs.by == ("player", "team") and clubs.player_ids == (1,)
    assert count.by == ("player",) and count.source == clubs.name
    assert (count.metrics[0].op, count.metrics[0].column) == ("distinct", "team")
    (clubs,) = ask("Which teams did Travis Best play for in the 2001-02 season?").stages
    assert clubs.player_ids == (6,) and clubs.season == "2001-02" and not clubs.end_season
    assert clubs.by == ("player", "team")
    opponents, count = ask("How many different teams did Stephen Curry face 2015-16?").stages
    assert opponents.by == ("player", "opponent") and opponents.player_ids == (3,)
    assert count.metrics[0].column == "opponent"
    ordinary = ask("How many games did Travis Best play for Chicago 2001-02?")
    assert ordinary.calculation == "count" and ordinary.team_ids == (CHI,)


@pytest.mark.parametrize("query", ["Luka top 5 games", "bottom three games for Kevin Love"])
def test_ranking_games_requires_a_measure(query):
    with pytest.raises(Clarification, match="statistic"):
        ask(query + " 2025-26")


@pytest.mark.parametrize(
    "words,metric,order,limit",
    [
        ("Luka top 5 games by points", "pts", "desc", 5),
        ("Kevin Love 3 best rebounding games", "reb", "desc", 3),
        ("Bottom 4 games by assists for Tatum", "ast", "asc", 4),
        ("Top 5 scoring games", "pts", "desc", 5),
    ],
)
def test_ranked_games_keep_the_game_key(words, metric, order, limit):
    q = ask(words + " 2025-26")
    assert q.groups == ("player", "game") and q.calculation == "total"
    assert (q.metric, q.rank, q.limit, q.include_ties) == (metric, order, limit, True)


def test_scoring_for_against_and_requested_units():
    avg = ask("Stephen Curry points on the Lakers 2025-26")
    assert avg.opponent_ids == (LAL,) and not avg.team_ids and avg.calculation == "average"
    total = ask("how many points did Luka have on the Celtics 2025-26")
    assert total.opponent_ids == (BOS,) and not total.team_ids and total.calculation == "total"
    assert total == ask("How many points did Luka score against Boston in 2025-26?")
    member = ask("Stephen Curry on the Warriors PPG 2025-26")
    assert member.team_ids == (GSW,) and not member.opponent_ids
    roster = ask("Who had the most points on the Lakers in 2025-26?")
    assert roster.groups == ("player",) and roster.team_ids == (LAL,) and not roster.opponent_ids
    with pytest.raises(Clarification, match="for this team or against"):
        ask("Who scored the most points on Boston in 2025-26?")


def test_requested_order_is_distinct_from_playing_against_others():
    q = ask("Luka vs SGA vs Jokic ppg 2025-26")
    assert q.player_ids == (2, 5, 4) and q.metric == "pts" and q.calculation == "average"
    assert not q.rank and not q.steps
    assert q == ask("Compare Luka versus SGA vs Jokic PPG 2025-26")
    assert q == ask("PPG Luka vs SGA vs Jokic 2025-26")
    bare = ask("Kevin Love vs Tatum vs LeBron James 2017-18")
    assert bare.player_ids == (7, 8, 1) and "avg_reb" in bare.analysis.measures
    versus = ask("Luka assists vs Jokic in 2025-26")
    assert versus.player_ids == (2,)
    assert versus.steps[0].player_id == 4 and versus.steps[0].side == "opponent"
    with pytest.raises(Clarification, match="different"):
        ask("Jokic vs Tatum vs Jokic apg")
    with pytest.raises(Clarification, match="opposing"):
        ask("Tatum PPG vs Luka vs Jokic")
    with pytest.raises(Clarification, match="two players"):
        ask("Tatum vs Luka vs Jokic head to head")


@pytest.mark.parametrize("outcome,wl", [("loss", "L"), ("win", "W")])
def test_one_outcome_versus_cumulative_credits(outcome, wl):
    single = ask(f"Most points in a {outcome} 2025-26")
    assert single.groups == ("player", "game") and single.steps[0].wl == wl
    assert single.limit == 1 and single.rank == "desc" and single.include_ties
    assert single.calculation == "total"
    team = ask(f"most assists by a team in a {outcome} 2025-26")
    assert team.groups == ("team", "game") and team.steps[0].wl == wl
    plural = "wins" if wl == "W" else "losses"
    cumulative = ask(f"Most points in {plural} 2025-26")
    assert cumulative.calculation == "total" and cumulative.groups == ("player",)
    assert cumulative.steps[0].wl == wl
    with pytest.raises(Clarification, match="player's or a team's"):
        ask(f"Highest scoring game in a {outcome} 2025-26")


@pytest.mark.parametrize(
    "query,order",
    [
        ("Best defensive rating", "asc"),
        ("Defensive rating leaders", "asc"),
        ("Worst defensive rating", "desc"),
        ("Top 5 teams by defensive rating descending", "desc"),
        ("Top 5 teams by defensive rating ascending", "asc"),
        ("Top 5 teams with the highest defensive ratings", "desc"),
        ("Top 5 teams with the best defensive ratings", "asc"),
        ("Bottom 5 teams by DRTG", "desc"),
        ("Lowest defensive rating", "asc"),
    ],
)
def test_evaluating_defense_and_ordering_the_numbers(query, order):
    q = ask(query + " 2025-26")
    assert q.subject == "team" and q.metric == "def_rating" and q.rank == order
    assert q.limit == (5 if "5" in query else None)


def test_defense_needs_a_measure_and_an_appropriate_actor():
    with pytest.raises(Clarification, match="points allowed"):
        ask("Best defensive team 2025-26")
    with pytest.raises(Clarification, match="highest or lowest"):
        ask("Best and highest defensive rating in 2025-26")
    with pytest.raises(Unsupported, match="team results"):
        ask("Players with best defensive rating 2025-26")
    q = ask("What team gave up the least points per game in 2025-26?")
    assert q.subject == "team" and q.metric == "opp_pts" and q.rank == "asc"


def test_bench_individual_and_collective():
    for question, mode in (
        ("Bench scoring leaders", "average"),
        ("Bench leaders in total points", "total"),
        ("Who scored the most points off the bench", "total"),
    ):
        q = ask(question + " 2025-26")
        assert q.groups == ("player",) and q.metric == "pts" and q.calculation == mode
        assert q.steps[0].value == "bench"
    q = ask("Lakers bench scoring leaders 2025-26")
    assert q.groups == ("player",) and q.team_ids == (LAL,) and q.rank == "desc"
    team = ask("Which team scored the most points off the bench in 2025-26?")
    assert team.stages[-1].by == ("team",)
    assert team.stages[-1].rank.column == "total_pts"
    assert ask("Which bench had the highest PPG in 2025-26?").stages[-1].rank.column == "avg_pts"


def test_when_requires_the_actual_occurrence_and_retains_the_cut():
    q = ask("When was the last time the Lakers played the Celtics in 2025-26?")
    assert q == ask("When did the Lakers play Boston last 2025-26?")
    against, cut = q.steps
    assert q.calculation == "games" and against.ids == (BOS,) and cut.last == 1
    q = ask("When did Jokic last score 40+ in 2025-26?")
    assert q.steps[0].min_value == 40 and q.steps[1].last == 1
    q = ask("When did Jokic and Luka play each other 2025-26?")
    assert q.calculation == "games" and q.player_ids == (4,)
    assert q.steps[0].side == "opponent" and q.steps[0].player_id == 2
    with pytest.raises(Unsupported, match="schedules"):
        ask("When do the Bulls play the Knicks?")


def test_qualify_the_average_or_total_before_counting_people():
    sample, people = ask(
        "How many players averaged 20+ points per game min 50 games 2025-26?"
    ).stages
    assert sample.by == ("player",) and sample.measures == ("avg_pts",)
    assert sample.minimums[0].minimum == 50
    assert (sample.having[0].op, sample.having[0].value) == ("ge", 20)
    assert people.metrics[0].column == "player" and people.source == sample.name
    sample, teams = ask("How many teams averaged over 115 points per game 2025-26?").stages
    assert sample.subject == "team" and sample.by == ("team",)
    assert sample.having[0].op == "gt" and teams.metrics[0].column == "team"
    mixed = ask("Who had 1,000+ points and 500+ rebounds in 2025-26?")
    assert mixed.analysis.measures == ("total_pts", "total_reb") and not mixed.steps
    assert [t.value for t in mixed.analysis.having] == [1000, 500]
    total, _ = ask("How many players scored at least 2,000 points in 2008-09?").stages
    assert total.season == "2008-09" and total.measures == ("total_pts",)
    assert total.having[0].value == 2000
    with pytest.raises(Clarification, match="exactly"):
        ask("How many players scored 2000 points in 2008-09?")
    once = ask("How many players had 20+ points in any game in 2025-26?")
    assert once.calculation == "distinct_players" and once.steps[0].min_value == 20
    performances = ask("How many 50 point performances were there in 2025-26?")
    assert performances.group_by == "all" and performances.calculation == "count"
    assert performances.steps[0].min_value == 50


def test_total_points_conceded_is_a_team_measure():
    total = ask("Which teams allowed the most total points 2025-26?")
    assert total.subject == "team" and total.metric == "opp_pts"
    assert total.calculation == "total" and total.rank == "desc"
    avg = ask("Who gave up the fewest points per game 2025-26?")
    assert avg.metric == "opp_pts" and avg.calculation == "average" and avg.rank == "asc"


def test_followups_edit_only_the_underlying_qualified_sample():
    original = ask("How many teams has Luka played for")
    q = original
    for change in ("What about Tatum?", "Against Boston", "When he scored 30+", "By month"):
        q, _ = refine(q, change, resolver=PEOPLE.get)
    clubs, counts = q.stages
    assert clubs.by == ("player", "team", "month") and counts.by == ("player", "month")
    assert clubs.player_ids == (8,) and clubs.opponent_ids == (BOS,)
    assert clubs.steps[0].min_value == 30 and counts.metrics == original.stages[1].metrics
    assert original.stages[0].player_ids == (2,) and not original.stages[0].steps
    sample = ask("How many players averaged a double-double in 2025-26?")
    changed, _ = refine(sample, "In the playoffs")
    changed, _ = refine(changed, "By month")
    assert changed.stages[0].season_type == "Playoffs"
    assert changed.stages[0].compute == sample.stages[0].compute
    assert changed.stages[0].having == sample.stages[0].having
    assert changed.stages[1].by == ("month",)
    with pytest.raises(Clarification, match="sample"):
        refine(ask("Compare Luka points in 2023-24 and 2024-25"), "In the playoffs")


def test_plural_ranked_games_are_pageable_without_an_explicit_number():
    single = ask("Luka best game by Game Score 2025-26")
    games = ask("Luka best games by Game Score 2025-26")
    assert games.groups == single.groups == ("player", "game")
    assert games.metric == single.metric == "game_score"
    assert games.rank == single.rank == "desc"
    assert single.limit == 1 and games.limit is None
