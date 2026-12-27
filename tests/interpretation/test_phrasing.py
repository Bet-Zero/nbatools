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


def test_career_and_schedule_windows_keep_the_clock_even_with_trailing_qualifiers():
    (stage,) = read(
        "Jay Blue scoring in his first hundred career appearances before age 22, 2017-18 to 2019-20"
    ).stages
    assert stage.player_ids == (31,) and stage.end_season == "2019-20"
    assert (
        stage.window.reset == "career" and stage.window.size == 100 and stage.window.max_age == 21
    )
    (team,) = read(
        "How many assists did Avery record in his team's last 14 games in 2024-25, including absences?"
    ).stages
    assert team.by == ("player", "team") and team.window.clock == "team"
    assert team.window.size == 14 and team.measures == ("total_ast", "avg_ast")
    with pytest.raises((Clarification, Unsupported)):
        read("Avery points in his last 12 appearances including absences in 2024-25")


def test_milestones_take_one_count_and_keep_the_comparison_boundary():
    for count in ("1,000", "one thousand", "1000"):
        hit, dates, sample = read(
            f"What was Avery's APG after crossing {count} points in 2022–23?"
        ).stages
        assert hit.having[0].column == "total_pts" and hit.having[0].value == 1000
        assert dates.metrics[0].op == "min" and sample.boundary.op == "gt"
        assert sample.measures == ("avg_ast",) and sample.player_ids == (10,)
    with pytest.raises((Clarification, Unsupported)):
        read("Avery APG after crossing 1,00 points in 2022-23")


def test_rolling_adjacent_and_date_based_samples_do_not_share_boundaries():
    (best,) = read("Every player's highest scoring six-game stretch in 2023–24").stages
    assert (
        best.window.mode == "rolling" and best.window.size == 6 and best.rank.within == ("player",)
    )
    before, after, diff = read(
        "Compare APG in the final 7 appearances before a team change and the next 9 after in 2023–24"
    ).stages
    assert before.window.size == 7 and after.window.size == 9 and diff.on == ("player", "move")
    move, date, early, late, change = read(
        "Compare second quarter assists in bench appearances before and after each player's first team change in 2024–25, minimum six games on each side"
    ).stages
    assert not move.steps and not move.period and date.metrics[0].op == "min"
    assert early.period == late.period == "Q2" and early.steps[0].value == "bench"
    assert early.boundary.op == "lt" and late.boundary.op == "ge"
    assert early.minimums[0].minimum == late.minimums[0].minimum == 6
    assert change.compute[0].args == ("later.avg_ast", "prior.avg_ast")
    with pytest.raises((Clarification, Unsupported)):
        read(
            "Compare Q2 scoring in starts before and after each player's first team change, minimum six games on each side only in November on a weekend"
        )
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


def test_natural_comparison_direction_eligibility_and_baseline():
    regular, post, paired = read(
        "Top 6 in playoff APG improvement over regular season in 2024-25 with no drop in FT%, "
        "at least 42 regular season games and 7 in playoffs"
    ).stages
    assert [s.minimums[0].minimum for s in (regular, post)] == [42, 7]
    assert paired.rank.top == 6 and paired.compute[0].args == ("post.avg_ast", "regular.avg_ast")
    assert paired.having[-1].value == "regular.ft_pct"
    a, b, c = read("Whose 3P% went up most in wins compared to losses in 2025-26?").stages
    assert a.steps[0].wl == "L" and b.steps[0].wl == "W"
    assert c.compute[0].op == "difference" and c.rank.top == 1
    a, b, c = read("How much did playoff scoring change from Q2 to Q4 in 2025-26?").stages
    assert a.period == "Q2" and b.period == "Q4" and a.season_type == b.season_type == "Playoffs"
    a, b, c = read("Which players beat the league average RPG in 2025-26?").stages
    assert b.metrics[0].weight == "games" and c.having[0].op == "gt"
    a, b, c = read(
        "Who averaged the most APG above their season average in wins in 2025-26?"
    ).stages
    assert a.steps[0].wl == "W" and not b.steps and c.on == ("player",)
    assert c.compute[0].args == ("sample.avg_ast", "baseline.avg_ast")


def test_distributions_ranking_and_clocks():
    (s,) = read(
        "Who were the most consistent scorers in 2025-26 as measured by standard deviation?"
    ).stages
    assert s.rank.column == "sd_pts" and s.rank.order == "asc"
    (s,) = read(
        "Rank players by median rebounds and standard deviation in 2025–26 with percentiles"
    ).stages
    assert s.rank.percentile and s.measures == ("avg_reb", "median_reb", "sd_reb")
    (s,) = read(
        "Break down APG by rest advantage and wins or losses, include subtotals in 2024-25"
    ).stages
    assert s.grid and s.by == ("player", "outcome") and s.subtotals == ("rest_band",)
    (s,) = read("Top 7 scoring share and points per minute in wins, min 16 games in 2024-25").stages
    assert [op.op for op in s.compute] == ["share", "per_minute"] and s.minimums[0].minimum == 16
    assert s.rank.top == 7 and s.rank.column == "share"
    (s,) = read("Who had the most assists per 36 in 2024-25? At least 41 games.").stages
    assert s.compute[0].args == ("total_ast", "total_minutes") and s.compute[1].args == (
        "per_minute",
        36,
    )
    assert s.minimums[0].minimum == 41 and s.rank.top == 1
    (s,) = read("Who put up triple double averages in 2024-25 in at least 30 games?").stages
    assert s.compute[0].op == "count_if" and s.having[0].value == 3
    a, b, c = read(
        "Compare the 12 games before and after a player's first team change in 2024-25 by APG"
    ).stages
    for step in (a, b):
        assert step.rank.top == 1 and step.rank.within == ("player",) and step.window.size == 12
    assert c.on == ("player", "move") and c.compute[0].args == ("after.avg_ast", "before.avg_ast")
    q = read("Top 7 teams by points allowed per 100 possessions in 2025-26")
    assert q.subject == "team" and q.metric == "def_rating" and q.limit == 7


def test_upstream_and_period_clauses_go_to_their_own_stages():
    a, b, c = read(
        "Who put up at least 23 points and 8 rebounds a game versus the 6 best defenses in 2 or "
        "more seasons from 2019–20 to 2023–24 with at least 11 games each season?"
    ).stages
    assert a.rank.top == 6 and a.rank.order == "asc" and a.rank.within == ("season",)
    assert b.minimums[0].minimum == 11 and b.member.on == {"opponent": "team", "season": "season"}
    assert b.measures == ("avg_pts", "avg_reb") and [t.value for t in b.having] == [23, 8]
    assert c.having[0].value == 2
    (s,) = read("Which team scored the most per game in each quarter in 2024-25?").stages
    assert s.by == ("team", "period") and s.rank.within == ("period",) and s.rank.top == 1
    a, b = read(
        "Top players by Q4 eFG% in wins after losing the third quarter, minimum 32 attempts in 2025-26"
    ).stages
    assert a.period == "Q3" and a.subject == "team" and b.period == "Q4"
    assert b.steps[0].wl == "W" and b.minimums[0].minimum == 32 and b.minimums[0].stat == "fga"
    q = read(
        "Bottom 3 reserves by Q2 FG% change before and after switching teams in 2024-25, minimum 6 games"
    )
    move, debut, a, b, c = q.stages
    assert not move.steps and move.window.mode == "after_move" and debut.metrics[0].op == "min"
    assert a.boundary.op == "lt" and b.boundary.op == "ge" and a.period == b.period == "Q2"
    assert a.steps[0].value == "bench" and b.minimums[0].minimum == 6
    assert c.rank.order == "asc" and c.rank.top == 3


def test_action_shorthand_distinguishes_passes_from_attempts():
    scope = " in games 0022500003 and 0022500622"
    (s,) = read("Who made the most left corner 3s" + scope).stages
    assert s.shots.zone == "left_corner" and s.measures == ("total_fg3m",)
    (s,) = read("Which shooter passer pairs made the most assisted corner threes" + scope).stages
    assert s.shots.zone == "corner" and s.by == ("player", "passer") and s.rank.top == 1
    (s,) = read("Show clutch turnovers and points by team" + scope).stages
    assert s.basis == "clutch" and s.measures == ("total_tov", "total_pts") and s.by == ("team",)
    with pytest.raises((Clarification, Unsupported)):
        read("Which shooter passer pairs made the most corner three point attempts" + scope)


def test_rank_size_and_direction_apply_to_the_requested_subject():
    (each,) = read(
        "Which four players recorded the fewest rebounds per game in each half in 2024-25?"
    ).stages
    assert each.period == "halves" and each.by == ("player", "period")
    assert each.rank.top == 4 and each.rank.within == ("period",) and each.rank.order == "asc"
    assert each.rank.column == "avg_reb"
    scope = " in games 0022500003,0022500622"
    (pairs,) = read(
        "Rank the top six passer and shooter duos in assisted left corner threes made" + scope
    ).stages
    assert pairs.by == ("player", "passer") and pairs.rank.top == 6
    assert pairs.shots.zone == "left_corner" and pairs.rank.column == "total_fg3m"
    assert pairs.game_ids == ("0022500003", "0022500622")
    (teams,) = read("Which teams led in clutch turnovers and points" + scope + "? Top 3").stages
    assert teams.subject == "team" and teams.measures == ("total_tov", "total_pts")
    assert teams.rank.top == 3 and teams.rank.column == "total_tov"
    rate = read("Top 3 teams by clutch points per game" + scope)
    assert rate.basis == "clutch" and rate.calculation == "average"
    with pytest.raises((Clarification, Unsupported)):
        read("Which three players hit the most right corner threes" + scope + ", bottom four")


def test_distributive_for_each_wording_binds_the_subject_and_filters():
    teams = read("Give me the FG% and PPG of every team at home in 2024-25")
    assert teams.subject == teams.group_by == "team" and teams.steps[0].venue == "home"
    assert teams.analysis.measures == ("fg_pct", "avg_pts")
    people = read("Show assists per game for each player on the road in 2023-24")
    assert people.subject == people.group_by == "player" and people.steps[0].venue == "away"
    assert people.analysis.measures == ("avg_ast",)
    with pytest.raises((Clarification, Unsupported)):
        read("The PPG of each player only on Thursdays in 2024-25")


@pytest.mark.parametrize(
    "question",
    [
        "Most consistent scorers in 2024-25",
        "Top 5 players by points per 100 possessions in 2024-25",
        "Top 5 assists per 0 minutes in 2024-25",
        "Top starters by Q3 PPG change before and after switching teams in 2024-25 only in June on TV",
        "Who put up 23 points and 8 rebounds versus the 6 best defenses in 2024-25?",
    ],
)
def test_calculations_reject_unknown_qualifiers_or_missing_units(question):
    with pytest.raises((Clarification, Unsupported)):
        read(question)


def test_occurrences_keep_their_eligible_games():
    for text in (
        "In 2025-26 how often did Jay Blue score at least 31 points in wins?",
        "What share of games did Jay Blue score 31+ in wins in 2025-26?",
        "Jay Blue 31+ point games frequency in wins in 2025-26",
    ):
        source, measure = read(text).stages
        assert source.by == ("player", "game") and source.player_ids == (31,)
        assert len(source.steps) == 1 and source.steps[0].wl == "W"
        assert source.compute[0].tests[0].value == 31
        assert source.compute[0].tests[0].op == "ge"
        assert measure.compute[0].args == ("matching_games", "eligible_games")
    both = read("How often did Avery have 20+ points and over 6 assists in 2024-25?")
    assert not both.stages[0].steps
    assert [(t.column, t.op) for t in both.stages[0].compute[0].tests] == [
        ("total_pts", "ge"),
        ("total_ast", "gt"),
    ]
    event = read("How often did Avery score 20+ when he had over 6 assists in 2024-25?")
    assert event.stages[0].steps[0].stat == "ast"
    assert event.stages[0].steps[0].strict_min
    assert event.stages[0].measures == ("total_pts",)
    home = read("In what fraction of games did the home team win in 2024-25?")
    assert home.subject == "team" and home.group_by == "all" and home.metric == "win_pct"
    city = read("How often did the Knicks score above 120 points at home in 2025-26?")
    assert city.stages[0].by == ("team", "game")
    assert city.stages[0].steps[0].venue == "home"
    assert city.stages[0].compute[0].tests[0].op == "gt"
    either = read("How often did Avery have 20+ points or more than 6 assists?")
    checks, indicator, eligible = either.stages[0].compute
    assert checks.tests == both.stages[0].compute[0].tests
    assert (indicator.tests[0].op, indicator.tests[0].value) == ("ge", 1)
    assert eligible.tests[0].column == "games"
    with pytest.raises((Clarification, Unsupported)):
        read("How often did Avery have 20+ points or more than 6 assists and 4 steals?")
    assert read("How many times did Avery score 20+?").calculation == "count"


def test_competition_comparisons_preserve_independent_minimums_and_named_subjects():
    direct = read(
        "Which players averaged more assists in the playoffs than in the regular season in 2024-25, minimum 41 regular season games and 6 playoff games?"
    )
    a, b, change = direct.stages
    assert a.minimums[0].minimum == 41 and b.minimums[0].minimum == 6
    assert change.compute[0].args == ("post.avg_ast", "regular.avg_ast")
    assert change.having[0].op == "gt" and change.having[0].value == 0
    for text in (
        "Compare Avery PPG in the regular season vs the playoffs in 2023-24",
        "Avery regular season vs playoff PPG in 2023-24",
        "What was the change in Avery's PPG from regular season to playoffs in 2023-24?",
    ):
        regular, playoffs, delta = read(text).stages
        assert regular.player_ids == playoffs.player_ids == (10,)
        assert regular.season == playoffs.season == "2023-24"
        assert regular.season_type == "Regular Season" and playoffs.season_type == "Playoffs"
        assert delta.compute[0].args == ("post.avg_pts", "regular.avg_pts") and not delta.having
    first, second, improvement = read(
        "Whose FG% went up most in wins versus losses in 2025-26, minimum 10 games each?"
    ).stages
    assert first.minimums[0].minimum == second.minimums[0].minimum == 10
    assert first.steps[0].wl == "L" and second.steps[0].wl == "W" and improvement.rank.top == 1


def test_named_benchmarks_include_the_weight_and_do_not_imply_a_league_rank():
    sample, population, benchmark, relative = read("Avery FG% vs league average in 2025-26").stages
    assert sample.player_ids == (10,) and not population.player_ids
    assert benchmark.metrics[0].weight == benchmark.metrics[1].column == "total_fga"
    assert benchmark.metrics[1].op == "sum"
    assert relative.rank is None
    assert read("Avery scoring change from losses to wins in 2025-26").stages[-1].rank is None
    assert read("Avery assists per 36 minutes in 2025-26").stages[0].rank is None
    assert read("Top 10 FG% above league average in 2025-26").stages[-1].rank.top == 10


def test_statistical_rank_accepts_in_by_or_for_before_the_measure():
    for phrase in ("in", "by", "for"):
        (stage,) = read(f"Top 6 players {phrase} median points in wins in 2025-26").stages
        assert stage.rank.top == 6 and stage.rank.column == "median_pts"
        assert stage.steps[0].wl == "W"


def test_superlatives_bind_the_direction_cutoff_and_each_floor_to_the_right_stage():
    regular, post, difference = read(
        "Who improved their APG most in the postseason versus the regular season in 2023–24 "
        "with no drop in FG%, at least 43 regular season games and six playoff games? Top seven"
    ).stages
    assert [stage.minimums[0].minimum for stage in (regular, post)] == [43, 6]
    assert difference.having[1].value == "regular.fg_pct" and difference.rank.top == 7
    assert difference.compute[0].args == ("post.avg_ast", "regular.avg_ast")
    early, late, change = read(
        "Which four players increased their scoring the most from the second quarter to "
        "the fourth in the 2025-26 playoffs with at least nine games?"
    ).stages
    assert early.period == "Q2" and late.period == "Q4"
    assert early.season_type == late.season_type == "Playoffs"
    assert early.minimums[0].minimum == late.minimums[0].minimum == 9
    assert change.rank.top == 4 and change.compute[0].args == ("after.avg_pts", "before.avg_pts")
    with pytest.raises(Clarification):
        read("Which 5 players raised PPG the most from Q1 to Q4 in 2025-26? Top 6")


def test_weights_and_result_specific_minima_do_not_change_the_wrong_population():
    sample, total, rank = read(
        "Who finished furthest above the league average RPG in 2023–24? "
        "Weight by games played, top 12 with at least 42 games"
    ).stages
    assert sample.minimums[0].minimum == 42 and total.metrics[0].column == "avg_reb"
    assert total.metrics[0].weight == "games" and rank.rank.top == 12 and rank.on == ()
    sample, baseline, rank = read(
        "Which eight players improved APG the most in losses compared to their own season "
        "average in 2024-25? Minimum 17 losses."
    ).stages
    assert not baseline.steps and not baseline.minimums
    assert sample.steps[0].wl == "L" and sample.minimums[0].minimum == 17
    assert rank.compute[0].args == ("sample.avg_ast", "baseline.avg_ast") and rank.rank.top == 8
    with pytest.raises(Clarification):
        read("Who was furthest above league average FG% in 2023-24? Weighted by games")
    with pytest.raises((Clarification, Unsupported)):
        read("Which 4 players raised PPG most in wins vs their season average, minimum 15 losses?")


def test_compound_measures_keep_their_shared_sample_and_accumulators():
    (row,) = read(
        "Rank the top four players by their share of team points in losses and show "
        "points per minute in 2023-24, minimum 16 games"
    ).stages
    assert row.rank.top == 4 and row.steps[0].wl == "L" and row.minimums[0].minimum == 16
    assert [op.args for op in row.compute] == [
        ("total_pts", "total_team_pts"),
        ("total_pts", "total_minutes"),
    ]
    (grid,) = read(
        "Break down APG and free throw rate by rest advantage and venue, "
        "including subtotals, minimum 41 games in 2023–24"
    ).stages
    assert grid.measures == ("avg_ast", "fta_rate") and grid.by == ("player", "venue")
    assert grid.grid and grid.subtotals == ("rest_band",) and grid.minimums[0].by == ("player",)


def test_consistency_requires_an_explicit_measure_and_ranks_small_spreads_first():
    (sample,) = read(
        "Which players averaging at least 7.5 APG were most consistent in 2024–25? "
        "Show population standard deviation, median assists and percentiles with at least 36 games."
    ).stages
    assert sample.measures == ("avg_ast", "median_ast", "sd_ast") and sample.rank.percentile
    assert sample.having[0].column == "avg_ast" and sample.having[0].value == 7.5
    assert sample.minimums[0].minimum == 36 and sample.rank.order == "asc"
    (best,) = read("Top five most consistent scorers by standard deviation in 2023–24").stages
    assert best.rank.top == 5 and best.rank.order == "asc" and best.rank.column == "sd_pts"
    with pytest.raises(Clarification):
        read("Which 25 PPG scorers were most consistent in 2024-25?")
    with pytest.raises(Clarification):
        read("Which 20 PPG scorers were most consistent by standard deviation and median steals?")


@pytest.mark.parametrize(
    "action, equivalent, stat, low, high",
    [
        ("make five or more threes", "have 5+ threes", "fg3m", 5, None),
        ("make 3 or fewer field goals", "have at most 3 field goals", "fgm", None, 3),
        ("make ten or more free throws", "have 10+ free throws", "ftm", 10, None),
        ("grab 15+ rebounds", "record at least 15 rebounds", "reb", 15, None),
        ("grab 8 or more rebounds", "have 8+ rebounds", "reb", 8, None),
    ],
)
def test_named_box_actions_preserve_the_comparison_and_count(action, equivalent, stat, low, high):
    def count(words):
        return read(f"How many games did Jay Blue {words} in 2025-26?")

    q = count(action)
    assert q == count(equivalent)
    assert q.calculation == "count" and q.player_ids == (31,)
    (step,) = q.steps
    assert (step.stat, step.min_value, step.max_value) == (stat, low, high)


def test_counting_rebounds_with_an_outcome_leaves_other_actions_unresolved():
    q = read("How many times did Lee grab 15+ rebounds in a loss in 2025-26?")
    assert q == read("How many times did Lee record 15+ rebounds in a loss in 2025-26?")
    assert q.calculation == "count" and q.steps[-1].wl == "L"
    for action in ("grab 5+ threes", "make 7 or more rebounds", "almost make five or more threes"):
        with pytest.raises((Unsupported, Clarification)):
            read(f"How many games did Avery {action} in 2025-26?")
