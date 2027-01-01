"""Qualification belongs to a person, a set of games or an output group."""

from datetime import date

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, interpret
from nbatools.interpretation.followup import refine

RESOLVE = {"rowan vale": 93, "orin brook": 83}.get


def read(words):
    with request_calendar(date(2026, 12, 28)):
        q, notes = interpret(words, resolver=RESOLVE)
    assert Page(request=resolved_request(q)).request == q
    return q, " ".join(notes).lower()


@pytest.mark.parametrize(
    "sample,field,value",
    [
        ("against the Spurs", "opponent_ids", (1610612759,)),
        ("in March", "start_date", date(2019, 3, 1)),
        ("in February", "end_date", date(2019, 2, 28)),
    ],
)
def test_losing_record_is_computed_after_selection(sample, field, value):
    q, notes = read(f"Which teams had a losing record {sample} in 2018-19?")
    (stage,) = q.stages
    assert getattr(stage, field) == value and not stage.steps
    assert stage.by == ("team",) and stage.measures == ("win_pct", "wins", "losses")
    (cut,) = stage.having
    assert (cut.column, cut.op, cut.value) == ("win_pct", "lt", 0.5)
    assert "selected games" in notes


@pytest.mark.parametrize(
    "sample,stat",
    [
        ("in overtime", "overtimes"),
        ("in overtime games", "overtimes"),
        ("on the second night of a back to back", "rest"),
        ("on second nights of back-to-backs", "rest"),
    ],
)
def test_count_after_qualifying_team_records(sample, stat):
    q, _ = read(f"In 2017-18 how many teams had a winning record {sample}?")
    stage, count = q.stages
    assert stage.period is None and stage.by == ("team",) and not stage.rank
    (step,) = stage.steps
    assert step.stat == stat
    assert (step.min_value, step.max_value) == ((1, None) if stat == "overtimes" else (None, 0))
    assert stage.having[0].op == "gt" and stage.having[0].value == 0.5
    (metric,) = count.metrics
    assert (count.source, metric.op, metric.column) == (stage.name, "distinct", "team")


def test_own_sample_record_and_opposing_standings_can_have_opposite_direction():
    q, _ = read("Teams with a worse than .500 record vs teams over .500 in 2010-11")
    (stage,) = q.stages
    (own,) = stage.having
    (opp,) = stage.steps
    assert (own.column, own.op, own.value) == ("win_pct", "lt", 0.5)
    assert (opp.owner, opp.stat, opp.min_value, opp.strict_min) == (
        "opponent",
        "standing_pct",
        0.5,
        True,
    )
    q, _ = read("Teams with a road record worse than .500 in 2010-11")
    assert q.stages[0].having[0].op == "lt" and q.stages[0].steps[0].venue == "away"
    q, _ = read("In November 2018 how many teams were .500 or worse?")
    assert q.stages[0].having[0].op == "le" and len(q.stages) == 2
    assert str(q.stages[0].start_date) == "2018-11-01"
    q, _ = read("Which teams against Sacramento went above .500 in 2011-12?")
    assert q.stages[0].opponent_ids == (1610612758,) and q.stages[0].having[0].op == "gt"
    q, _ = read("Teams whose record was worse than .500 in overtime in 2016-17")
    assert q.stages[0].steps[0].stat == "overtimes" and q.stages[0].having[0].op == "lt"


def test_selected_games_decide_record_on_both_sides_of_a_window():
    opening, _ = read("Teams above .500 in their first 13 games in 2018-19")
    recent, _ = read("Teams below .500 in their last 11 games in 2018-19")
    a, b = opening.stages[0], recent.stages[0]
    assert (a.window.mode, a.window.size, a.having[0].op) == ("first", 13, "gt")
    assert b.steps[0].last == 11 and b.having[0].op == "lt"
    with pytest.raises(Clarification, match="separately"):
        read("Teams with a winning record at home or on the road in 2018-19")


def test_distinct_roster_members_with_joint_totals_keep_role_and_club():
    q, notes = read(
        "How many rookie forwards on the Pistons had 390 points and 180 rebounds in 2017-18?"
    )
    stage, count = q.stages
    assert stage.team_ids == (1610612765,) and not stage.opponent_ids
    assert [(s.field, s.value) for s in stage.steps] == [("rookie", "yes"), ("position", "F")]
    assert [(h.column, h.op, h.value) for h in stage.having] == [
        ("total_pts", "ge", 390),
        ("total_reb", "ge", 180),
    ]
    assert stage.by == ("player",) and count.metrics[0].column == "player"
    assert count.metrics[0].op == "distinct" and "each qualifying player once" in notes


def test_population_modifiers_do_not_choose_the_unit():
    q, _ = read("In 2015-16 which centers recorded over 115 blocks in wins?")
    (cut,) = q.analysis.having
    assert (cut.column, cut.op, cut.value) == ("total_blk", "gt", 115)
    assert q.steps[0].value == "C" and q.steps[1].wl == "W"
    q, _ = read("Which Pacers players had 130 blocks in one game in 2016-17?")
    assert q.subject == "player" and q.team_ids == (1610612754,)
    assert q.steps[0].stat == "blk" and q.steps[0].min_value == 130
    q, _ = read("How many rookies scored 29+ points in 2015-16?")
    assert q.calculation == "distinct_players" and q.steps[0].field == "rookie"
    assert q.steps[1].stat == "pts" and q.steps[1].min_value == 29
    q, _ = read("Which guards had at least 7 assists per game in 2013-14?")
    assert q.analysis.having[0].column == "avg_ast" and q.steps[0].value == "G"


def test_cumulative_player_subject_survives_membership_and_verb_variations():
    ref, _ = read("How many Hawks players had 370 assists in 2011-12")
    assert ref.stages[0].team_ids == (1610612737,)
    assert ref.stages[0].having[0].column == "total_ast"
    assert ref.stages[1].metrics[0].column == "player"
    for actor in ("players with Atlanta", "of the Hawks players", "Atlanta players"):
        q, _ = read(f"How many {actor} have recorded 370 assists in 2011-12")
        assert q == ref
    q, _ = read("How many centers reached 115 blocks in a season in 2011-12?")
    assert q.stages[0].having[0].column == "total_blk" and q.stages[0].by == ("player",)


def test_partitive_phrases_keep_the_people_being_counted():
    q, _ = read("How many of the Hornets had 840 points in 2016-17?")
    assert q == read("How many Hornets players had 840 points in 2016-17?")[0]
    assert q.stages[0].having[0].column == "total_pts"
    q, _ = read("Which of the Jazz scored 840 points in 2016-17?")
    assert q.team_ids == (1610612762,) and q.analysis.having[0].column == "total_pts"
    q, _ = read("Show me the centers who had over 540 rebounds in 2016-17")
    assert q == read("Which of the centers had over 540 rebounds in 2016-17?")[0]
    assert q.steps[0].value == "C" and q.analysis.having[0].column == "total_reb"
    q, _ = read("How many centers have put up a total of 33 assists in 2016-17?")
    assert q.stages[0].having[0].column == "total_ast"


@pytest.mark.parametrize(
    "phrase,lo,hi",
    [("1 point", 1, 1), ("6", 6, 6), ("10", 10, None), ("16 points", 16, None)],
)
def test_ranked_margin_convention_in_both_directions(phrase, lo, hi):
    for outcome, wl in (("won", "W"), ("lost", "L")):
        q, notes = read(f"Which team {outcome} the most games by {phrase} in 2013-14?")
        result, margin = q.steps
        assert (q.groups, q.rank, q.calculation, result.wl) == (("team",), "desc", "count", wl)
        assert (margin.stat, margin.min_value, margin.max_value) == ("abs_margin", lo, hi)
        assert ("exactly" if hi else "at least") in notes


def test_margin_count_without_a_named_club_and_without_an_outcome():
    for question in (
        "Most games won by 14 in 2014-15",
        "Who had the most wins by 14 points in 2014-15",
        "Most 14-point wins by a team in 2014-15",
        "Which team won the most games by 14 in 2014-15",
    ):
        q, notes = read(question)
        assert (q.groups, q.calculation, q.rank) == (("team",), "count", "desc")
        assert q.steps[0].wl == "W" and q.steps[1].min_value == 14
        assert q.steps[1].max_value is None and "at least 14" in notes
    q, _ = read("How many games were decided by 14 points in 2014-15?")
    assert q.calculation == "distinct_games" and q.groups == ()
    assert q.steps[0].min_value == q.steps[0].max_value == 14
    with pytest.raises(Clarification, match="wins, losses"):
        read("Most games by 14 points in 2014-15")
    with pytest.raises(Clarification, match="count teams"):
        read("How many teams won the most games by 14 points in 2014-15?")


def test_explicit_margin_wording_overrides_the_convention():
    q, notes = read("Timberwolves games decided by 17 points in 2014-15")
    assert q.steps[0].min_value == q.steps[0].max_value == 17 and "exactly 17" in notes
    q, _ = read("Suns losses by at least 3 points in 2013-14")
    assert q.steps[1].min_value == 3 and q.steps[1].max_value is None
    q, _ = read("Suns losses by under 17 points in 2013-14")
    assert q.steps[1].strict_max and q.steps[1].max_value == 17


def test_ranking_wins_and_ranking_by_wins_are_different():
    for words in ("Hawks best 6 road victories", "Top 6 road wins by Atlanta"):
        q, notes = read(words + " in 2014-15")
        assert q.team_ids == (1610612737,) and q.groups == ("team", "game")
        assert (q.metric, q.rank, q.limit, q.include_ties) == ("margin", "desc", 6, True)
        assert q.steps[0].venue == "away" and q.steps[1].wl == "W"
        assert "margin" in notes
    q, _ = read("Top 6 teams by wins in 2014-15")
    assert q.groups == ("team",) and q.calculation == "count" and q.steps[0].wl == "W"
    with pytest.raises(Clarification, match="winning margins"):
        read("Hawks worst wins in 2014-15")
    q, _ = read("Atlanta's top 2 playoff wins in 2015")
    assert q == read("Top 2 Atlanta playoff wins in 2015")[0]
    assert q.season_type == "Playoffs" and q.groups == ("team", "game") and q.limit == 2
    assert q.metric == "margin" and q.rank == "desc" and q.steps[0].wl == "W"
    q, _ = read("Best team win percentage in 2014-15")
    assert q.groups == ("team",) and q.metric == "win_pct" and q.calculation == "rate"
    q, _ = read("Best win-loss record against the Bucks in 2014-15")
    assert q.calculation == "record" and q.rank == "desc" and q.opponent_ids == (1610612749,)


def test_unclear_ownership_must_not_fall_back_to_the_nearest_actor():
    with pytest.raises(Clarification, match="player's box"):
        read("Rowan Vale blocks with Orin Brook in the lineup and 4+ assists")
    with pytest.raises(Clarification, match="Whose games"):
        read("Rowan Vale in the lineup")
    with pytest.raises(Clarification, match="each opponent"):
        read("Rowan Vale steals by opponent minimum 3 games per team")


def test_disclosures_describe_the_actual_cut_grid_and_open_end():
    grid, note = read(
        "Break down APG by rest advantage and venue including subtotals minimum 26 games in 2016-17"
    )
    assert grid.stages[0].grid and grid.stages[0].minimums[0].by == ("player",)
    assert "per player before splitting into rest bands" in note
    q, note = read("Rowan Vale points after March 21 2017")
    assert str(q.start_date) == "2017-03-22" and q.end_season == "2026-27"
    assert "2017-03-22 through available games in 2026-27" in note
    q, note = read("Rowan Vale assists at home in his last 14 games in 2016-17")
    assert q.steps[0].last == 14 and q.steps[1].venue == "home"
    assert "last 14 games before keeping only home games" in note


@pytest.mark.parametrize("outcome,synonym", [("wins", "victories"), ("losses", "defeats")])
def test_series_result_stays_at_series_grain(outcome, synonym):
    q, _ = read(f"How many series {synonym} did Indiana have in the 2014 playoffs?")
    assert q.calculation == "series_" + outcome and not q.steps
    assert q == read(f"Indiana series {outcome} in the 2014 playoffs")[0]


@pytest.mark.parametrize(
    "question,stat,by,amount",
    [
        ("Rowan Vale 3P% by opponent minimum 19 attempts", "fg3a", ("player", "opponent"), 19),
        ("Kings FG% by month minimum 275 FGA", "fga", ("team", "month"), 275),
        ("Rowan Vale FT% by venue min 46 attempts", "fta", ("player", "venue"), 46),
        ("Rowan Vale FG% by opponent at least 42 shot attempts", "fga", ("player", "opponent"), 42),
        ("Top 6 FG% by month minimum 87 attempts", "fga", ("player", "month"), 87),
        ("Worst FG% game by Rowan Vale minimum 8 attempts", "fga", ("player", "game"), 8),
    ],
)
def test_attempt_volume_uses_the_displayed_group(question, stat, by, amount):
    q, notes = read(question + " in 2017-18")
    (floor,) = q.analysis.minimums
    assert (floor.stat, floor.by, floor.minimum) == (stat, by, amount)
    assert q.groups == by and not q.steps and not q.min_attempts
    assert "attempt minimum" in notes and by[1] in notes


def test_attempt_floors_and_game_floors_are_independent():
    stem = "Rowan Vale 3P% by opponent in 2017-18 minimum "
    q, _ = read(stem + "24 games overall and 22 attempts")
    assert [f.by for f in q.analysis.minimums] == [("player",), ("player", "opponent")]
    q, _ = read(stem + "3 games and 85 attempts overall")
    assert [f.by for f in q.analysis.minimums] == [("player", "opponent"), ("player",)]
    assert q == read(stem + "85 attempts overall and 3 games")[0]
    assert read(stem + "22 attempts")[0] == read(stem + "22 attempts against each team")[0]
    with pytest.raises(Clarification, match="each opponent"):
        read(stem + "22 attempts per team")
    with pytest.raises(Clarification, match="whole season"):
        read(stem + "85 attempts in the whole season in his last 15 games")


def test_opponent_rank_uses_the_rate_and_the_grouped_sample():
    q, _ = read(
        "Which opponent did Rowan Vale have the lowest FT% against in 2018-19 minimum 16 FTA?"
    )
    assert q.groups == ("player", "opponent") and q.rank == "asc"
    assert q.calculation == "rate" and q.analysis.rank_by == "ft_pct"
    assert q.analysis.minimums[0].by == q.groups and q.analysis.minimums[0].minimum == 16


def test_qualify_each_group_after_ordered_selection_without_discarding_games():
    stem = "Rowan Vale FG% by month in 2018-19 "
    q, _ = read(stem + "in his first 36 games minimum 68 attempts")
    (stage,) = q.stages
    assert (stage.window.mode, stage.window.size) == ("first", 36)
    assert stage.minimums[0].by == ("player", "month") and not stage.steps
    q, _ = read(stem + "in his last 21 games minimum 24 attempts")
    assert q.steps[0].last == 21 and q.analysis.minimums[0].by == ("player", "month")
    q, _ = read(stem + "in games with 14+ attempts")
    assert q.steps[0].stat == "fga" and q.steps[0].min_value == 14
    q, _ = read(stem + "minimum 14 attempts per game")
    assert not q.steps and not q.analysis.minimums
    assert q.analysis.having[0].column == "avg_fga"


def test_attempt_average_can_precede_the_minimum():
    stem = "Rowan Vale FT% by month in 2013-14 "
    average, _ = read(stem + "minimum 4 FTA per game")
    assert average.analysis.having[0].column == "avg_fta"
    for phrase in ("with a per-game minimum of 4 attempts", "per game min 4 FTA"):
        assert read(stem + phrase)[0] == average
    total, _ = read(stem + "minimum 4 FTA")
    assert total.analysis.minimums[0].by == ("player", "month")
    assert not total.analysis.having
    games, _ = read(stem + "in games with a per-game minimum of 4 FTA")
    assert games.steps[0].stat == "fta" and games.steps[0].min_value == 4
    with pytest.raises(Clarification, match="total attempts"):
        read(stem + "with a per-game minimum of 4 total FTA")
    q, _ = read("Best FG% in 2012-13 with a per-game minimum of 11 FGA and minimum 36 games")
    assert q.analysis.having[0].column == "avg_fga"
    assert q.analysis.minimums[0].stat == "games" and q.analysis.minimums[0].minimum == 36


def test_trailing_unit_stays_with_previous_volume_when_another_minimum_follows():
    stem = "Best FT% in 2016-17 with "
    q, _ = read(stem + "at most 4 attempts per game minimum 76 attempts")
    assert q == read(stem + "at most 4 FTA per game and minimum 76 FTA")[0]
    assert not q.steps
    (cut,) = q.analysis.having
    assert (cut.column, cut.op, cut.value) == ("avg_fta", "le", 4)
    (floor,) = q.analysis.minimums
    assert (floor.stat, floor.minimum, floor.by) == ("fta", 76, ("player",))


def test_presence_is_a_result_key_but_a_signed_gap_is_one_comparison():
    q, notes = read("Rowan Vale FG% with and without Orin Brook min 5 games and 77 FGA")
    assert q.split_by_player == 83 and not q.analysis.minimums
    assert [(c.column, c.value) for c in q.analysis.having] == [("games", 5), ("total_fga", 77)]
    assert "each side" in notes
    gap, notes = read("Rowan Vale FG% without minus with Orin Brook min 77 FGA")
    assert (gap.split_difference, gap.min_attempts) == ("without_minus_with", 77)
    assert "combined" in notes


def test_group_edit_carries_the_scope_implicit_or_explicit():
    for suffix, by in [("", ("player", "venue")), (" overall", ("player",))]:
        base, _ = read("Rowan Vale FT% in 2018-19 minimum 62 attempts" + suffix)
        grouped, _ = refine(base, "by venue", resolver=RESOLVE)
        assert grouped.analysis.minimums[0].by == by
        assert base.groups == ("player",)
    prior, _ = read("Rowan Vale FG% by opponent 23 attempt minimum in 2014-15")
    altered, notes = refine(prior, "by month", resolver=RESOLVE)
    assert altered.groups == ("player", "opponent", "month")
    assert altered.analysis.minimums[0].by == prior.groups
    assert "by player and opponent" in " ".join(notes)


@pytest.mark.parametrize(
    "question",
    [
        "Rowan Vale assists on March 11",
        "Denver record after Oct 23rd",
        "Scores for 3/14",
        "Who scored the most on Feb 6",
        "Spurs score 6 April",
        "Kings record between December 19 and January 8",
        "Suns record on May 7 from 2007-08 through 2009-10",
    ],
)
def test_a_calendar_day_cannot_inherit_the_default_season(question):
    with pytest.raises(Clarification, match="year"):
        read(question)


def test_dates_keep_the_single_calendar_anchor_and_other_constraints():
    q, _ = read("Spurs record from December 19 to January 8 2019")
    assert (q.start_date, q.end_date) == (date(2018, 12, 19), date(2019, 1, 8))
    q, _ = read("Pacers record after May 4 in 2018 playoffs")
    assert (q.start_date, q.season, q.end_season) == (date(2018, 5, 5), "2017-18", None)
    assert q.season_type == "Playoffs"
    q, _ = read("Who scored the most on November 23 in 2015-16?")
    assert q.start_date == q.end_date == date(2015, 11, 23) and q.rank == "desc"
    root, _ = read("Rowan Vale assists on the road in 2015-16")
    q, notes = refine(root, "on Feb 9", resolver=RESOLVE)
    assert q.start_date == q.end_date == date(2016, 2, 9)
    assert q.steps == root.steps and not root.start_date and "2015-16" in " ".join(notes)
    with pytest.raises(Clarification, match="replace"):
        refine(q, "on Feb 7", resolver=RESOLVE)
    spanning, _ = read("Rowan Vale assists from 2015-16 through 2018-19")
    with pytest.raises(Clarification, match="year"):
        refine(spanning, "on Feb 9", resolver=RESOLVE)


def test_rate_unit_is_independent_of_the_word_average():
    q, _ = read("How many rebounds a minute did Rowan Vale average in 2016-17?")
    assert q == read("Rowan Vale rebounds per minute in 2016-17")[0]
    assert q == read("How many rebounds did Rowan Vale average a minute in 2016-17?")[0]
    (rate,) = q.stages[0].compute
    assert rate.op == "per_minute" and rate.args == ("total_reb", "total_minutes")
    q, _ = read("How many points a minute did Rowan Vale score in 2016-17?")
    assert q.stages[0].compute[0].args == ("total_pts", "total_minutes")
    q, _ = read("Who scored the most points a minute in 2016-17 minimum 280 minutes?")
    (stage,) = q.stages
    assert stage.rank.column == "per_minute" and stage.rank.top == 1
    assert stage.having[0].column == "total_minutes" and stage.having[0].value == 280
    for wording in ("How many games a season did Rowan Vale play", "Rowan Vale steals a year"):
        with pytest.raises(Clarification, match="season"):
            read(wording)
    for unit in ("year", "season"):
        with pytest.raises(Clarification, match="across seasons"):
            read(f"Rowan Vale rebounds a {unit}")
    with pytest.raises(Clarification, match="per game or per minute"):
        read("Rowan Vale APG a minute")
    assert read("Most rebounds in a season")[0].groups == ("player", "season")


def test_score_has_a_clear_actor_or_stays_a_scoreboard():
    q, _ = read("Raptors average score against Boston in 2016-17")
    assert (q.metric, q.calculation, q.subject) == ("pts", "average", "team")
    assert q.team_ids == (1610612761,) and q.opponent_ids == (1610612738,)
    q, notes = read("Rowan Vale score in 2016-17")
    assert (q.metric, q.calculation, q.player_ids) == ("pts", "average", (93,))
    assert "points" in notes
    assert read("Rowan Vale Game Score in 2016-17")[0].metric == "game_score"
    assert read("Raptors vs Boston score 2016-17")[0].stages[0].measures == (
        "total_pts",
        "total_opp_pts",
    )
    q, _ = read("Rowan Vale assists during his rookie season in 2016-17")
    assert (q.steps[0].field, q.steps[0].value, q.metric) == ("rookie", "yes", "ast")
