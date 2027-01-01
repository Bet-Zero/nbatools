"""Plain input and shorthand must yield the same ordered request, offline."""

import pytest

from nbatools.interpretation import interpret

people = {"maxey": 1, "tyrese maxey": 1, "embiid": 2, "joel embiid": 2, "davis": 3}


def ask(text):
    return interpret(text + " in 2025–26", resolver=people.get)[0]


@pytest.mark.parametrize(
    ("question", "metric"),
    [
        (
            "Who averaged the most points in wins with at least five assists in 2025–26, minimum 10 such games?",
            "pts",
        ),
        ("Most rebounds in losses with at least 2 steals in 2024-25, minimum 8 games", "reb"),
    ],
)
def test_unnamed_leaders_do_not_resolve_stat_words_as_players(question, metric):
    def no_name(phrase):
        pytest.fail(f"Unexpected player lookup for {phrase}")

    request, _ = interpret(question, resolver=no_name)
    assert request.metric == metric and request.rank == "desc"
    assert not request.player_ids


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


def test_period_and_boundary_short_forms_keep_earlier_conditions_and_denominators():
    checks, period = ask("Q4 eFG% in wins after losing Q3 minimum 40 attempts").stages
    assert (checks.period, checks.subject, checks.steps[0].strict_max) == ("Q3", "team", True)
    assert period.period == "Q4" and period.steps[0].wl == "W"
    assert [(r.minimum, r.stat) for r in period.minimums] == [(40, "fga")]
    q = ask("Houston Q2 attempts")
    assert (q.period, q.calculation, q.metric) == ("Q2", "total", "fga")
    assert ask("Maxey PPG before 199 points") == ask(
        "How many points did Maxey average before 199 points?"
    )
    assert ask("Maxey PPG before 199 points") == ask("PPG for Maxey before reaching 199 points")


def test_explicit_three_player_list_keeps_measure_order():
    q = ask("Compare Davis, Maxey, and Embiid APG and PPG")
    assert q.player_ids == (3, 1, 2)
    assert q.analysis.measures == ("avg_ast", "avg_pts") and not q.steps


def test_paired_direction_means_the_same_side_in_both_conditions():
    game = interpret("How often did teams win despite losing the turnover battle in 2024-25?")[0]
    assert (game.matchup.stat, game.matchup.direction) == ("tov", "more")
    game = interpret("What was the win percentage for teams that were outrebounded in 2025-26?")[0]
    assert (game.matchup.stat, game.matchup.direction) == ("reb", "fewer")
    game = interpret(
        "How often did teams with more made threes and more turnovers win in 2025-26?"
    )[0]
    assert (game.matchup.stat, game.matchup.also_more) == ("fg3m", "tov")
    game = interpret(
        "How often did teams making 5+ more 3PM but grabbing fewer rebounds win in the 2025 playoffs?"
    )[0]
    assert (game.season_type, game.matchup.margin, game.matchup.lose) == ("Playoffs", 5, "reb")


def test_attempts_active_passive_and_eligible_finals_stay_distinct():
    assert ask("Win percentage of teams that took more free throws").matchup.stat == "fta"
    assert ask("Win percentage of teams that made more free throws").matchup.stat == "ftm"
    assert ask("How often did teams win if they attempted fewer 3s").matchup.stat == "fg3a"
    assert ask("How often did teams win when outrebounded").matchup.direction == "fewer"
    assert (
        ask("How often did the Sixers win when they outrebounded their opponent").matchup.direction
        == "more"
    )
    assert (
        ask("What percent of games did the team that made more threes win").matchup.denominator
        == "all"
    )
    secondary = ask(
        "How often did the loser make exactly 5 more threes and have exactly 2 fewer turnovers"
    ).matchup
    assert secondary.direction == "fewer" and secondary.also_more == "tov"
    assert secondary.exact_margin and secondary.margin == 5
    assert secondary.exact_secondary and secondary.secondary_margin == 2


def test_player_pair_measures_order_and_opposition_are_independent():
    q = ask("Maxey vs Embiid PPG APG and FG%")
    assert q.player_ids == (1, 2) and not q.steps
    assert q.analysis.measures == ("avg_pts", "avg_ast", "fg_pct")
    assert ask("Maxey versus Embiid rebounds per game").player_ids == (1, 2)
    assert ask("Davis, Maxey and Joel Embiid points per game").player_ids == (3, 1, 2)
    assert ask("Davis PPG vs Maxey").steps[0].side == "opponent"
    assert ask("Davis against Maxey PPG").steps[0].side == "opponent"
    assert ask("Davis vs Maxey head to head PPG").steps[0].op == "or"
    with pytest.raises(ValueError, match="different players"):
        ask("Maxey vs Tyrese Maxey APG")


def test_two_club_records_and_top_ranks():
    same_time = ask("Lakers and Celtics win-loss records")
    assert same_time.calculation == "record" and len(same_time.team_ids) == 2
    assert not same_time.opponent_ids
    head_to_head = ask("Lakers record vs Celtics")
    assert head_to_head.team_ids + head_to_head.opponent_ids == same_time.team_ids
    assert ask("top 10 in PPG").analysis.top == 10


def test_group_rank_clocks_and_fixed_list_word_orders():
    from nbatools.interpretation import Clarification, translate

    names = "BOS, LAL and CLE"
    assert translate(f"Records against one another for {names} in 2025-26") == translate(
        f"{names} records against each other in 2025-26"
    )
    dated = translate(
        "What were the records of the top 10 teams by win% against each other as of 2026-01-01?"
    )
    assert dated.team_ids is None and dated.matchup.ranking.clock == "as_of"
    assert dated.end_date.isoformat() == "2026-01-01"
    for wording in [
        "Top 10 teams by win percentage records against each other in 2025-26",
        "Records of top seven teams by defensive rating against each other as of 2025-12-25",
        "Top 3 teams by final win percentage entering each game records against each other",
        "Top 3 teams by win percentage before each game records against each other in the playoffs",
    ]:
        with pytest.raises(Clarification):
            translate(wording)


def test_stat_lines_preserve_two_sided_intent_and_associated_ids():
    q = ask("Maxey PPG and APG with and without Joel Embiid in wins")
    assert q.player_ids == (1,) and q.split_by_player == 2
    assert q.analysis.measures == ("avg_pts", "avg_ast") and q.steps[0].wl == "W"
    q = ask("Tyrese Maxey stats with and without Embiid")
    assert len(q.analysis.measures) == 9 and "fg3_pct" in q.analysis.measures
    assert ask("Maxey total points and assists w/o Embiid").analysis.measures == (
        "total_pts",
        "total_ast",
    )
