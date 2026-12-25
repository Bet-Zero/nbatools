"""Translate and round-trip game research without a published data installation."""

from datetime import date

import pytest
from pydantic import ValidationError

from nbatools.data.identity.alignment import BOS, CHI
from nbatools.data.seasons import request_calendar
from nbatools.engine.models import Context, Location, Outcome, Threshold
from nbatools.engine.page import Page, resolved_request
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation import Clarification, Unsupported, interpret
from nbatools.interpretation.followup import refine

PEOPLE = {"avery": 99, "lee": 42, "travis best": 77}


def ask(text):
    with request_calendar(date(2026, 12, 25)):
        request, _ = interpret(text, resolver=PEOPLE.get)
    assert Page(request=resolved_request(request)).request == request
    return request


def test_break_is_a_regular_season_predicate_or_a_concrete_since_date():
    before = ask("Avery PPG before the 2021 All-Star Game")
    assert before.season == "2020-21" and before.player_ids == (99,)
    assert before.steps == (Context(field="all_star", value="before"),)
    since = ask("Chicago record since the All-Star break")
    assert (since.season, since.end_season, since.start_date) == (
        "2025-26",
        "2026-27",
        date(2026, 2, 19),
    )
    assert since.team_ids == (CHI,) and since.calculation == "record" and not since.steps
    scoped = ask("Chicago record since the All Star break 2024-25")
    assert scoped.end_season is None and scoped.start_date is None
    assert scoped.steps == (Context(field="all_star", value="after"),)
    after = ask("Players averaging 30 after the All-Star break")
    assert after.season == "2025-26" and after.analysis.measures == ("avg_pts",)
    assert (
        after.analysis.having[0].column,
        after.analysis.having[0].op,
        after.analysis.having[0].value,
    ) == ("avg_pts", "ge", 30)
    assert after.steps == scoped.steps
    assert ask("Who is averaging 30 points after ASB in 2025-26?") == after
    assert ask("Avery points after the break this season").season == "2026-27"


def test_comparisons_keep_the_unit_and_both_qualification_samples():
    line = ask("Compare Avery's pre-break and post-break shooting percentages in 2022-23")
    assert line.groups == ("player", "all_star")
    assert line.analysis.measures == ("fg_pct", "fg3_pct", "ft_pct")
    league, summary = ask("Compare pre and post All-Star FG% and 3P% in 2015-16").stages
    assert league.subject == "team" and league.by == ("team", "all_star")
    assert summary.by == ("all_star",)
    assert [(c.op, c.args) for c in summary.compute] == [
        ("ratio", ("fgm", "fga")),
        ("ratio", ("fg3m", "fg3a")),
    ]
    first, last, compare = ask(
        "Top 3 scoring improvements after the break min 15 games 2024-25"
    ).stages
    assert first.steps[-1].value == "before" and last.steps[-1].value == "after"
    for part in (first, last):
        assert part.minimums[0].minimum == 15 and part.by == ("player",)
        assert part.measures == ("games", "avg_pts")
    assert compare.compute[0].args == ("after.avg_pts", "before.avg_pts")
    assert compare.rank.top == 3 and compare.having[0].op == "gt"
    a, b, loss = ask("biggest drops in FG% after the break min 100 attempts 2023-24").stages
    assert a.minimums == b.minimums and a.minimums[0].stat == "fga"
    assert loss.compute[0].args == ("before.fg_pct", "after.fg_pct")


def test_arena_research_preserves_building_designation_opponent_and_unit():
    request = ask("Avery APG at the Staples Center against Boston 2010-11")
    assert request == ask("Avery APG at Crypto.com Arena against Boston 2010-11")
    assert request.steps == (Context(field="arena", value="Crypto.com Arena"),)
    assert request.opponent_ids == (BOS,) and not request.team_ids
    assert request.metric == "ast" and request.calculation == "average"
    visiting = ask("Most points scored by a visiting player at MSG")
    assert visiting.groups == ("player", "game") and visiting.limit == 1 and visiting.include_ties
    assert visiting.season == "1996-97" and visiting.end_season == "2026-27"
    assert visiting.steps == (
        Context(field="arena", value="Madison Square Garden"),
        Location(venue="away"),
    )
    venue = ask("Chicago record at TD Garden in 2009-10")
    assert not venue.opponent_ids and venue.steps[0].value == "TD Garden"
    assert venue == ask("Chicago record in the FleetCenter 2009-10")
    assert ask("Chicago record in Boston 2009-10").opponent_ids == (BOS,)
    assert ask("Chicago record by arena 2025-26").groups == ("team", "arena")
    assert ask("Chicago record by venue 2025-26").groups == ("team", "venue")
    assert ask("Chicago record at the Spectrum 2008-09").steps[0].value == "The Spectrum"
    assert ask("Chicago record at Spectrum Center 2019-20").steps[0].value == "Spectrum Center"
    with pytest.raises(Clarification, match="Philadelphia"):
        ask("Chicago record at Spectrum")
    best = ask("Best shooting percentages at the United Center min 50 attempts 2015-16")
    assert best.metric == "fg_pct" and best.min_attempts == 50 and best.rank == "desc"
    assert ask("Travis Best highest scoring games at MSG").player_ids == (77,)


@pytest.mark.parametrize(
    ("text", "stat", "wl"),
    [
        ("Biggest comeback victories", "max_deficit", "W"),
        ("Top 5 blown leads", "max_lead", "L"),
        ("Largest halftime comebacks", "halftime_deficit", "W"),
        ("Biggest leads blown after the first quarter", "q1_lead", "L"),
        ("Largest comebacks entering the fourth quarter", "q3_deficit", "W"),
    ],
)
def test_outcome_does_not_change_the_perspective(text, stat, wl):
    q = ask(text + " in the 2022 playoffs")
    assert q.season == "2021-22" and q.season_type == "Playoffs"
    assert (q.subject, q.metric, q.rank, q.groups) == ("team", stat, "desc", ("team", "game"))
    assert q.steps == (Threshold(stat=stat, min_value=1), Outcome(wl=wl))


def test_game_state_cutoffs_at_checkpoint_vs_any_time():
    exact = ask("Chicago record when trailing by 10 at halftime 2025-26")
    assert exact.steps == (Threshold(stat="halftime_deficit", min_value=10, max_value=10),)
    lower = ask("Chicago record down 10+ at halftime 2025-26")
    assert lower.steps == (Threshold(stat="halftime_deficit", min_value=10),)
    win = ask("Bulls wins after trailing by 10 in 2025-26")
    assert win.steps == (Threshold(stat="max_deficit", min_value=10), Outcome(wl="W"))
    losses = ask("How many times did Chicago lose after leading by over 12 points 2025-26?")
    assert losses.team_ids == (CHI,) and losses.calculation == "count"
    assert losses.steps == (
        Threshold(stat="max_lead", min_value=12, strict_min=True),
        Outcome(wl="L"),
    )
    leaders = ask("Teams with the most wins after trailing by 20 2021-22")
    assert leaders.groups == ("team",) and leaders.calculation == "wins"
    assert leaders.steps == (Threshold(stat="max_deficit", min_value=20),)
    compare = ask("Compare Chicago and Boston records after trailing by 15 2021-22")
    assert compare.team_ids == (CHI, BOS) and compare.calculation == "record"
    assert ask("Avery PPG when his team trailed by 15 2021-22").steps == compare.steps
    assert ask("Largest verified comeback victories").score_coverage == "verified_seasons"
    assert ask("Largest comeback in NBA history").score_coverage is None
    assert ask("comeback series wins 2021-22").steps[0].field == "situation"


def test_previous_game_filters_are_not_current_game_conditions():
    after = ask("Bulls record following a win on the road 2020-21")
    assert after.steps == (
        Context(field="previous_result", value="W"),
        Context(field="previous_venue", value="away"),
    )
    team = ask("Bulls road record after losing by over 12 2020-21")
    assert Context(field="previous_result", value="L") in team.steps
    assert (
        Threshold(stat="previous_margin", owner="team", max_value=-12, strict_max=True)
        in team.steps
    )
    assert Location(venue="away") in team.steps
    opponents = ask("Chicago record against opponents coming off double digit losses 2020-21")
    assert opponents.steps == (
        Context(field="previous_result", value="L", side="opponent"),
        Threshold(stat="previous_margin", owner="opponent", max_value=-10),
    )
    split = ask("Avery APG after wins vs losses 2019-20")
    assert split.groups == ("player", "previous_result")
    assert split.steps[0].op == "not" and split.steps[0].conditions[0].value == "opener"
    monday = ask("Bulls record on Mondays 2015-16")
    assert monday.steps == (Context(field="weekday", value="Monday"),)
    assert ask("Chicago record last Friday").start_date == date(2026, 12, 18)
    assert ask("Bulls record by day of the week 2014-15").groups == ("team", "weekday")


def test_contextual_edits_replace_the_dimension_and_keep_the_other_conditions():
    q = ask("Avery APG at MSG before the break 2022-23")
    for text in (
        "What about Lee?",
        "At TD Garden",
        "After the All-Star break",
        "On Saturdays",
        "By month",
    ):
        q, _ = refine(q, text, resolver=PEOPLE.get)
    assert q.groups == ("player", "month") and q.player_ids == (42,) and q.metric == "ast"
    assert [(c.field, c.value) for c in q.steps] == [
        ("arena", "TD Garden"),
        ("all_star", "after"),
        ("weekday", "Saturday"),
    ]
    record = ask("Bulls record following a double digit loss 2025-26")
    lead, _ = refine(record, "When leading by 10+ at halftime")
    edited, _ = refine(lead, "After a win")
    assert edited.steps == (
        Threshold(stat="halftime_lead", min_value=10),
        Context(field="previous_result", value="W"),
    )
    study = ask("Biggest scoring improvements after the break 2025-26")
    paired, _ = refine(study, "Against Boston")
    assert all(s.opponent_ids == (BOS,) for s in paired.stages[:2])
    assert paired.stages[2] == study.stages[2]
    with pytest.raises(Clarification):
        refine(q, "In the playoffs")


@pytest.mark.parametrize(
    "text",
    [
        "Avery points at Boston Garden 2002-03",
        "Avery points at the Garden",
        "Lee at MSG or TD Garden PPG",
        "Avery PPG after the break in the playoffs",
        "Avery PPG before the break after the break",
        "Bulls wins after trailing by exactly 8 at any point",
        "Bulls wins after trailing with 2 minutes remaining",
        "Biggest comeback in the fourth quarter 2024-25",
        "Largest fourth quarter comebacks",
        "Games where Chicago trailed by 15 and led by 10",
        "Chicago record following a loss to the Knicks",
        "Chicago record after losing 3 in a row",
        "Chicago record after his loss",
        "Chicago wins when trailing at halftime or tied at halftime",
        "Chicago record since Saturday",
        "Avery points not on weekends",
    ],
)
def test_do_not_drop_or_replace_evidence_requirements(text):
    with pytest.raises((Unsupported, Clarification)):
        ask(text)


def test_structured_unsupported_site_and_side_are_rejected():
    with pytest.raises(ValidationError):
        Context(field="arena", value="Boston")
    with pytest.raises(ValidationError):
        Context(field="all_star", value="after", side="opponent")


def test_ranks_are_independent_across_seasons_splits_and_sites():
    before, after, comparison = ask(
        "Biggest PPG increases after the break 2021-22 through 2025-26 min 20 games each"
    ).stages
    assert before.by == after.by == comparison.on == ("player", "season")
    assert before.minimums == after.minimums and before.minimums[0].by == before.by
    assert not comparison.rank.within
    annual = ask("Top 3 PPG improvements after the break each year since 2021 min 15 games").stages[
        -1
    ]
    assert annual.rank.within == ("season",) and annual.rank.top == 3
    (split,) = ask("Top 5 three point shooters pre/post break 2022-23 min 75 attempts").stages
    assert (split.rank.top, split.rank.within, split.rank.column) == (5, ("all_star",), "fg3_pct")
    assert split.minimums[0].by == ("player", "all_star")
    (two_sites,) = ask("Top 3 scorers at MSG and United Center 2023-24").stages
    assert two_sites.rank.within == ("arena",)
    assert two_sites.steps[0].op == "or"
    assert [c.value for c in two_sites.steps[0].conditions] == [
        "Madison Square Garden",
        "United Center",
    ]
    assert ask("Avery PPG change since the break").stages[0].season == "2025-26"


def test_each_building_keeps_independent_ranks_floors_and_roles():
    query = ask("Who scored the most points as a visiting player at each arena in 2025-26?")
    (board,) = query.stages
    assert board.by == ("player", "game", "arena") and board.steps == (Location(venue="away"),)
    assert (board.rank.column, board.rank.within, board.rank.top) == ("total_pts", ("arena",), 1)
    per_game = ask("Most points by a visiting player per game at MSG min 3 games 2024-25")
    assert per_game.calculation == "average" and "game" not in per_game.groups
    (rates,) = ask("Best shooting percentages at each arena min 200 attempts 2025-26").stages
    assert rates.rank.within == ("arena",) and rates.rank.column == "fg_pct"
    assert rates.minimums[0].by == ("player", "arena")
    named = ask("Which arena does Avery average the most points in min 5 games 2025-26?")
    (ranked,) = named.stages
    assert ranked.by == ("player", "arena") and ranked.rank.order == "desc"
    assert ranked.measures == ("avg_pts",) and ranked.minimums[0].minimum == 5
    assert ranked.minimums[0].by == ranked.by and not ranked.rank.within
    assert ask("Chicago record in London at the O2 2025-26") == ask(
        "Chicago record at the O2 Arena in London 2025-26"
    )
    with pytest.raises(Clarification, match="visiting"):
        ask("Most points by an opposing player at Staples 2025-26")


def test_previous_location_and_margin_can_appear_in_either_order():
    first = ask("Chicago record coming off a double digit road loss in 2025-26")
    assert first == ask("Chicago record after a road double digit loss in 2025-26")
    assert first.steps == (
        Context(field="previous_result", value="L"),
        Context(field="previous_venue", value="away"),
        Threshold(stat="previous_margin", owner="team", max_value=-10),
    )
    with pytest.raises(Clarification):
        ask("Chicago record after a home 10 point road loss 2025-26")


def test_arena_exclusions_are_independent_of_home_games_and_team_defense():
    q = ask("Bulls home record away from the United Center 2023-24")
    assert q.steps[0].op == "not" and q.steps[0].conditions[0].value == "United Center"
    assert q.steps[1] == Location(venue="home")
    allowed = ask("How many points have the Bulls allowed at MSG in 2025-26")
    assert (allowed.calculation, allowed.metric, allowed.team_ids) == ("total", "opp_pts", (CHI,))
    assert not allowed.opponent_ids and allowed.steps[0].value == "Madison Square Garden"
    with pytest.raises(Clarification, match="different physical"):
        ask("Chicago record at Staples Center and Crypto.com Arena 2024-25")


def test_state_rankings_distinguish_team_count_record_and_individual_games():
    leaders = ask("Which teams blew the most leads of 15 or more points in 2025-26?")
    assert leaders.groups == ("team",) and leaders.calculation == "losses"
    assert leaders.steps == (Threshold(stat="max_lead", min_value=15),)
    one = ask("Biggest comeback by each team 2024-25")
    assert one.groups == ("team",) and one.calculation == "high" and not one.limit
    assert one.metric == "max_deficit" and one.steps[-1] == Outcome(wl="W")
    average = ask("Average largest lead for Chicago 2024-25")
    assert average.metric == "max_lead" and average.calculation == "average" and not average.steps
    count, total = ask("How many teams won after trailing by 12 2025-26?").stages
    assert count.steps[-1] == Outcome(wl="W")
    assert (total.metrics[0].op, total.metrics[0].column) == ("distinct", "team")
    source, rate = ask("How often do teams lose after leading by 10 2025-26").stages
    assert source.steps == (Threshold(stat="max_lead", min_value=10),)
    assert rate.compute[0].args == ("losses", "games")
    assert all(m.op == "sum" for m in rate.metrics)
    ranking = ask("Top 5 teams by wins after trailing by 20 in 2025-26")
    assert ranking.groups == ("team",) and ranking.calculation == "wins" and ranking.limit == 5


def test_opposition_and_checkpoint_perspective_survive_composition():
    own = ask("Chicago record when down by 15 or more points 2025-26")
    assert own == ask("Chicago record when their opponents led by 15 points or more 2025-26")
    assert own == ask("Chicago record when they trail by 15+ in 2025-26")
    q = ask("Boston record when winning at halftime against teams with a winning record 2023-24")
    assert q.steps[0] == Threshold(stat="halftime_lead", min_value=1)
    assert q.steps[1] == Threshold(
        stat="standing_pct", owner="opponent", min_value=0.5, strict_min=True
    )
    assert ask("Bulls record when they trail entering the fourth 2024-25").steps == (
        Threshold(stat="q3_deficit", min_value=1),
    )
    player = ask("Avery biggest comeback 2025-26")
    assert player.player_ids == (99,) and player.groups == ("player", "game")
    assert player.metric == "max_deficit" and player.steps[-1] == Outcome(wl="W")


def test_cup_uses_fall_year_and_never_assumes_championship_coverage():
    cup = ask("Chicago record in the 2023 NBA Cup group stage")
    assert cup.season == "2023-24" and cup.steps == (Context(field="cup_stage", value="group"),)
    assert cup == ask("Chicago record in In-Season Tournament group play 2023-24")
    assert cup == ask("Chicago record in NBA Cup group games in 2023")
    q = ask("Chicago record in the quarterfinals of the 2024 NBA Cup")
    assert q.steps[0].value == "quarterfinal" and q.season == "2024-25"
    assert ask("Chicago record in regular season NBA Cup games 2023-24").steps[0].value == "cup"
    assert ask("Chicago record by NBA Cup stage 2025-26").groups == ("team", "cup_stage")
    other, _ = refine(cup, "In the NBA Cup semifinals")
    assert other.team_ids == cup.team_ids and other.steps == (
        Context(field="cup_stage", value="semifinal"),
    )
    with pytest.raises(Clarification, match="championship"):
        ask("Chicago record in the NBA Cup 2025-26")
    with pytest.raises(Unsupported, match="championship"):
        ask("Who won the 2024 NBA Cup?")


def test_named_score_actor_and_final_outcomes_are_independent():
    lost_ground = ask("Bulls record against Boston when the Celtics led at halftime 2025-26")
    assert lost_ground == ask("Chicago record when Boston was ahead at the half 2025-26")
    assert lost_ground.steps == (Threshold(stat="halftime_deficit", min_value=1),)
    assert lost_ground.team_ids == (CHI,) and lost_ground.opponent_ids == (BOS,)
    own = ask("Chicago record vs Boston when the Bulls led at halftime 2025-26")
    assert own.steps == (Threshold(stat="halftime_lead", min_value=1),)
    score = ask("Chicago record after losing by 15 at the half 2025-26")
    assert score.steps == (Threshold(stat="halftime_deficit", min_value=15, max_value=15),)
    prior = ask("Chicago record after losing by 15 points or more 2025-26")
    assert prior.steps == (
        Context(field="previous_result", value="L"),
        Threshold(stat="previous_margin", owner="team", max_value=-15),
    )
    assert ask("How many 20-point leads did Boston blow this season?").steps == (
        Threshold(stat="max_lead", min_value=20),
        Outcome(wl="L"),
    )
    assert ask("Bulls came back from 20 points 2025-26") == ask(
        "Chicago wins after being down 20 2025-26"
    )
    assert ask("What were the 5 biggest comebacks in 2025-26?").limit == 5
    assert ask("Chicago PPG in comeback wins 2025-26").steps.count(Outcome(wl="W")) == 1
    for text in (
        "Chicago PPG in comeback losses",
        "Avery PPG when Boston led at halftime",
        "Most points by a player after trailing by 10",
    ):
        with pytest.raises(Clarification):
            ask(text)


def test_shot_types_rolling_history_and_dated_break_anchor():
    q = ask("Avery three point shooting percentages before and after the break 2025-26")
    assert q == ask("How did Avery shoot from deep before vs after the break in 2025-26?")
    assert q.metric == "fg3_pct" and not hasattr(q, "analysis")
    assert ask("How did Avery shoot at MSG?").analysis.measures == ("fg_pct", "fg3_pct", "ft_pct")
    history = ask("Avery career FG% before and after the All-Star break")
    assert (history.season, history.end_season) == ("1996-97", "2025-26")
    anchored = ask("Chicago record since the 2025 All-Star break")
    assert (anchored.start_date, anchored.end_season) == (date(2025, 2, 19), "2026-27")
    assert not anchored.steps
    first, last, _ = ask("Top scoring improvements after the break since 2019-20").stages
    assert first.end_season == last.end_season == "2025-26"


def test_filtered_minutes_rate_and_contextual_edits():
    q = ask("How many assists per 36 did Avery average on Mondays in 2024-25?")
    assert q == ask("How many assists did Avery average per 36 minutes on Mondays 2024-25?")
    (part,) = q.stages
    assert part.measures == ("total_ast", "total_minutes") and part.compute[-1].args[-1] == 36
    assert part.steps == (Context(field="weekday", value="Monday"),)
    paired = ask("Top 5 scoring improvements after the break min 10 games 2025-26")
    home, _ = refine(paired, "At home")
    away, _ = refine(home, "On the road")
    for comparison, site in [(home, "home"), (away, "away")]:
        for sample in comparison.stages[:2]:
            assert sample.steps[0] == Location(venue=site)
            assert sample.steps[1].field == "all_star" and len(sample.steps) == 2
        assert comparison.stages[-1] == paired.stages[-1]
    q = ask("Chicago record 2025-26")
    selected, _ = refine(q, "At MSG when trailing at halftime")
    assert selected.steps == (
        Context(field="arena", value="Madison Square Garden"),
        Threshold(stat="halftime_deficit", min_value=1),
    )
    splits, _ = refine(q, "By previous result")
    assert splits == ask("Chicago record by previous result 2025-26")
    cup, _ = refine(q, "By NBA Cup stage")
    with pytest.raises(Clarification):
        refine(cup, "In the playoffs")


def test_results_days_and_rank_grain_for_score_states():
    peak = ask("Top 5 teams by largest comeback 2025-26")
    assert peak.groups == ("team",) and peak.metric == "max_deficit" and peak.calculation == "high"
    assert peak.limit == 5 and peak.include_ties
    assert ask("Top 5 comeback victories 2025-26").groups == ("team", "game")
    (undefeated,) = ask("Teams undefeated when leading at halftime in 2025-26").stages
    assert undefeated.having[0].column == "losses" and undefeated.having[0].value == 0
    games = ask("Boston games tied at halftime in 2025-26")
    assert games.calculation == "games" and all(s.max_value == 0 for s in games.steps)
    matched, games, freq = ask(
        "What percentage of games were tied after the third quarter 2025-26?"
    ).stages
    assert matched.score_fields == ("q3_deficit", "q3_lead")
    with pytest.raises(ValidationError):
        StudyRequest.model_validate(
            {"version": "2", "stages": [matched.model_dump() | {"by": ["team"]}]}
        )
    assert games.by == ("game",) and not freq.by
    assert all(x.op == "max" for x in games.metrics)


def test_score_extremes_constrain_both_sides_without_inventing_a_timeline():
    neutral = ask("How many games did neither team lead by more than 10 points 2025-26?")
    strict = ask("How many games did neither team lead by 10+ in 2025-26?")
    assert neutral.calculation == strict.calculation == "distinct_games"
    for request, below in ((neutral, False), (strict, True)):
        assert request.steps == tuple(
            Threshold(stat=k, max_value=10, strict_max=below) for k in ("max_lead", "max_deficit")
        )
    both = ask("How many games did both teams lead by double digits in 2025-26?")
    assert both.steps == tuple(Threshold(stat=k, min_value=10) for k in ("max_lead", "max_deficit"))
    assert ask("Chicago record in games they never trailed 2025-26").steps == (
        Threshold(stat="max_deficit", max_value=0),
    )
    with pytest.raises(Unsupported, match="ordered scoring histories"):
        ask("Chicago record after leading by 10 and then trailing by 5 2025-26")


def test_ordered_quarter_scores_and_final_margins_preserve_outcomes():
    switch = ask(
        "Chicago record after trailing by 5+ at halftime but leading entering the fourth 2025-26"
    )
    assert switch.steps == (
        Threshold(stat="halftime_deficit", min_value=5),
        Threshold(stat="q3_lead", min_value=1),
    )
    all_three = ask(
        "Chicago record after leading at the end of each of the first three quarters in 2025-26"
    )
    assert all_three.steps == tuple(
        Threshold(stat=k, min_value=1) for k in ("q1_lead", "halftime_lead", "q3_lead")
    )
    winning = ask("Chicago average margin of victory in 2025-26")
    losing = ask("Chicago average margin of defeat in 2025-26")
    all_games = ask("Chicago average point differential in 2025-26")
    assert winning.steps == (Outcome(wl="W"),) and losing.steps == (Outcome(wl="L"),)
    assert not all_games.steps and winning.metric == all_games.metric == "margin"
    assert losing.metric == "abs_margin" and winning.calculation == losing.calculation == "average"


def test_qualified_comparisons_and_independent_boards():
    left, right, pair = ask(
        "Who averaged 25 points and 7 assists both before and after the All-Star break in 2025-26 min 10 games?"
    ).stages
    assert left.having == right.having and pair.on == ("player",)
    assert [(c.column, c.op, c.value) for c in left.having] == [
        ("avg_pts", "ge", 25),
        ("avg_ast", "ge", 7),
    ]
    assert all(part.minimums[0].minimum == 10 for part in (left, right))
    separated = ask("Who averaged 25+ ppg before versus after the ASB 2025-26?")
    assert separated.groups == ("player", "all_star") and separated.analysis.within == ("all_star",)
    count = ask("How many players averaged 25 on both sides of the break each season since 2018?")
    assert count.stages[-1].by == ("season",)
    assert count.stages[-2].on == ("player", "season")
    q = ask("Most points scored after the break in a single season")
    assert (q.season, q.end_season, q.groups) == ("1996-97", "2025-26", ("player", "season"))
    assert ask("Chicago PPG after the break from 2023-24 to 2026-27").end_season == "2026-27"
    with pytest.raises(Clarification, match="increases or declines"):
        ask("Biggest difference in PPG after the break 2025-26")


def test_club_and_opponent_apply_to_qualified_players():
    q = ask("Which Bulls averaged 20 points against the Celtics after the break 2025-26?")
    assert q == ask("Players averaging 20 points for Chicago vs Boston post break 2025-26")
    assert q.team_ids == (CHI,) and q.opponent_ids == (BOS,) and q.subject == "player"
    assert q.analysis.having[0].column == "avg_pts" and q.steps[0].field == "all_star"
    scored = ask("Which players scored 30 points a game after the break 2025-26?")
    assert scored == ask("Which players scored 30 points per game after the break 2025-26?")
    assert scored.analysis.having[0].value == 30
    strict = ask("Players averaging over 30 after All-Star weekend 2025-26")
    assert strict.analysis.having[0].op == "gt"
    (sample, counts) = ask("How many Chicago players averaged at least 5 assists 2025-26?").stages
    assert sample.team_ids == (CHI,) and counts.metrics[0].op == "distinct"


def test_minimums_on_named_splits_and_followups():
    (side,) = ask("Avery PPG pre and post break min 25 games 2025-26").stages
    assert side.minimums[0].by == side.by == ("player", "all_star")
    assert side.player_ids == (99,) and side.rank is None
    named = ask("Avery PPG min 5 games 2025-26")
    by_site, _ = refine(named, "By arena")
    (site,) = by_site.stages
    assert site.minimums[0].by == site.by == ("player", "arena") and site.rank is None
    (days,) = ask("Bulls record by weekday min 10 games 2025-26").stages
    assert days.minimums[0].by == days.by == ("team", "weekday")


def test_foreign_games_bubble_and_neutral_designations_are_different():
    london = ask("Who scored the most points in the London games in 2025-26?")
    assert london.steps == (Context(field="arena", value="The O2 Arena"),)
    assert not london.player_ids and london.calculation == "total"
    assert ask("Bulls record in Paris 2024-25") == ask("Bulls record at Accor Arena 2024-25")
    sites = ask(
        "How many NBA games were played outside of the United States and Canada since 2010?"
    )
    assert (
        sites.season == "2010-11" and sites.groups == () and sites.calculation == "distinct_games"
    )
    assert sites.steps[0].op == "or" and len(sites.steps[0].conditions) == 7
    neutral = ask("List NBA games at neutral sites 2025-26")
    assert neutral.steps == (Location(venue="neutral"),) and neutral.groups == ("game",)
    assert ask("Top 10 games by points in neutral arenas 2025-26").steps == neutral.steps
    restart = ask("Miami playoff record in the 2020 bubble")
    assert restart.season == "2019-20" and restart.season_type == "Playoffs"
    assert {s.value for s in restart.steps[0].conditions} == {
        "HP Field House",
        "VISA Athletic Center",
        "AdventHealth Arena",
    }
    with pytest.raises(Clarification, match="Canada"):
        ask("How many international games did Miami play in 2025-26?")


def test_followup_replaces_a_building_set_and_preserves_paired_qualification():
    europe = ask("Avery PPG in Europe 2025-26")
    msg, _ = refine(europe, "@MSG")
    assert msg == ask("Avery PPG at Madison Square Garden 2025-26")
    elsewhere = ask("Avery PPG away from TD Garden 2025-26")
    assert refine(elsewhere, "At MSG")[0] == msg
    with pytest.raises(Clarification, match="2019-20"):
        refine(europe, "In the bubble")
    with pytest.raises(Clarification, match="2019-20"):
        ask("Chicago record in the NBA bubble in 2022-23")
    london = ask("List the games in London by arena")
    assert london.season == "1996-97" and london.groups == ("game", "arena")

    count = ask("How many players averaged 25 on both sides of the break in 2025-26?")
    home, _ = refine(count, "At home")
    assert home.stages[2:] == count.stages[2:]
    for original, selected in zip(count.stages[:2], home.stages[:2], strict=True):
        assert selected.steps == (Location(venue="home"), *original.steps)
        assert selected.having == original.having


def test_recurring_calendar_distinguishes_holidays_from_dates():
    annual = ask("Avery career PPG on Christmas")
    assert annual.steps == (Context(field="calendar_day", value="12-25"),)
    assert annual.start_date is annual.end_date is None
    assert ask("Avery PPG on Christmas 2025").start_date == date(2025, 12, 25)
    assert ask("Avery PPG since Christmas 2025").start_date == date(2025, 12, 25)
    monthly, _ = refine(annual, "In January")
    assert monthly.steps == (Context(field="calendar_month", value="January"),)
    assert monthly == ask("Avery PPG in January over his career")
    assert ask("Chicago December record since 2015").steps[0].value == "December"
    assert ask("Avery APG by calendar month since 2017").groups == ("player", "calendar_month")
    assert ask("Avery stats on February 29 all time").steps[0].value == "02-29"
    with pytest.raises(ValidationError):
        Context(field="calendar_day", value="02-30")
    with pytest.raises(Clarification):
        ask("Avery career points on February 30")


def test_streaks_use_existing_run_selection_and_checkpoint_order():
    q = ask("Longest streak of comeback wins in 2025-26")
    assert (
        q.sequence == "longest"
        and q.subject == "team"
        and q.steps == (Threshold(stat="max_deficit", min_value=1), Outcome(wl="W"))
    )
    assert ask("Most consecutive games trailing after Q1 2025-26").steps == (
        Threshold(stat="q1_deficit", min_value=1),
    )
    counted = ask(
        "How many streaks of at least 3 games did Chicago have leading at halftime 2025-26?"
    )
    assert (counted.sequence, counted.minimum) == ("run_count", 3)
    assert counted.steps == (Threshold(stat="halftime_lead", min_value=1),)
    signed = ask("Best average point differential after three quarters 2025-26")
    assert signed.subject == "team" and signed.metric == "q3_margin" and not signed.steps
    own = ask("Chicago average margin after Q1 in wins 2025-26")
    assert own.metric == "q1_margin" and own.steps == (Outcome(wl="W"),)
    assert Threshold(stat="halftime_margin", max_value=-8).max_value == -8


def test_records_in_qualifying_games_and_standings_are_independent():
    (games,) = ask("Which teams have a winning record when trailing at halftime 2025-26?").stages
    assert games.steps == (Threshold(stat="halftime_deficit", min_value=1),)
    assert (games.having[0].column, games.having[0].op, games.having[0].value) == (
        "win_pct",
        "gt",
        0.5,
    )
    assert games.measures == ("wins", "losses", "win_pct")
    other = ask("Chicago record against teams with a winning record after leading by 10 2025-26")
    assert other.steps[-1] == Threshold(
        stat="standing_pct", owner="opponent", min_value=0.5, strict_min=True
    )
    pooled = ask("Record of teams after trailing by double digits at halftime in 2025-26")
    assert pooled.group_by == "all" and not pooled.rank
    conditions, frequency = ask("Which teams led at halftime most often 2025-26?").stages
    assert conditions.by == ("team", "game") and not conditions.steps
    assert frequency.by == ("team",)
    assert frequency.rank.column == "hit_rate" and frequency.rank.order == "desc"
    win = ask("Which team won most often after falling behind by 15 points 2025-26?")
    assert win.calculation == "record" and win.steps == (
        Threshold(stat="max_deficit", min_value=15),
    )


def test_team_designations_do_not_default_to_player_leaders():
    q = ask("Most points in a game at TD Garden as the road team in 2024-25")
    assert q.subject == "team" and q.calculation == "high"
    assert q.steps == (Context(field="arena", value="TD Garden"), Location(venue="away"))
    player = ask("Avery PPG as the away team at TD Garden 2024-25")
    assert player.player_ids == (99,) and player.steps == q.steps
    (tops,) = ask("Most points by a visiting team in a game at each arena 2025-26").stages
    assert tops.subject == "team" and tops.rank.within == ("arena",)
    assert tops.rank.top == 1 and "game" in tops.by
    with pytest.raises(Clarification, match="visiting"):
        ask("Most points at MSG by an opponent 2025-26")


def test_combining_a_lead_with_a_winning_margin_or_a_loss():
    losses = ask("How many 20 point leads were blown in 2025-26?")
    assert losses.steps == (Threshold(stat="max_lead", min_value=20), Outcome(wl="L"))
    assert losses.groups == () and losses.calculation == "distinct_games"
    board = ask("Which team has blown the most halftime leads 2025-26?")
    assert board.steps == (Threshold(stat="halftime_lead", min_value=1),)
    assert board.subject == "team" and board.calculation == "losses"
    final = ask("How many games did Chicago win by 10 after trailing at halftime in 2025-26?")
    assert final.steps == (
        Threshold(stat="halftime_deficit", min_value=1),
        Outcome(wl="W"),
        Threshold(stat="abs_margin", min_value=10, max_value=10),
    )
    assert final.calculation == "count" and final.team_ids == (CHI,)
    with pytest.raises(Clarification, match="halftime"):
        ask("Chicago leads blown after halftime 2025-26")


def test_score_rankings_keep_one_side_per_game_and_all_the_tied_leaders():
    (games,) = ask("Largest halftime comeback in the playoffs each season since 2018").stages
    assert games.by == ("team", "season", "game")
    assert games.score_fields == ("halftime_deficit",)
    assert games.steps == (Threshold(stat="halftime_deficit", min_value=1), Outcome(wl="W"))
    assert games.rank.within == ("season",) and games.rank.top == 1
    assert games.measures == ("total_team_pts", "total_opp_pts")
    with pytest.raises(ValidationError):
        StudyRequest(version="2", stages=[games.model_dump() | {"by": ["team", "season"]}])
    q = ask("Largest blown lead 2025-26")
    result, _ = refine(q, "By month")
    (by_month,) = result.stages
    assert by_month.rank.within == ("month",) and by_month.rank.column == "max_lead"
    assert by_month.steps == q.steps
    split, _ = refine(q, "Before vs after the break")
    assert split == ask("Largest blown lead before and after the All-Star break 2025-26")


def test_annual_rankings_and_aggregate_qualification_are_separate():
    totals = ask("Players with at least 1,500 points by season since 2017")
    assert totals.groups == ("player", "season")
    assert totals.analysis.having[0].column == "total_pts" and not totals.steps
    for scope, keys in (("in a season", ()), ("each season", ("season",))):
        a, count = ask(f"How many players scored 2,000+ points {scope} since 2015-16?").stages
        assert a.by == ("player", "season") and a.measures == ("total_pts",)
        assert a.having[0].value == 2000 and a.having[0].op == "ge"
        assert count.by == keys and count.metrics[0].op == "distinct"
    leaders = ask("Top 3 PPG after the All-Star break each season since 2021 min 20 games")
    assert leaders.analysis.within == ("season",) and leaders.analysis.top == 3
    assert leaders.analysis.minimums[0].by == ("player", "season")
    (field,) = ask("Who led the league in assists after the break each year since 2020?").stages
    assert field.rank.column == "total_ast" and field.rank.within == ("season",)
    assert field.rank.top == 1 and field.end_season == "2025-26"
    threshold = ask("Who averaged 30 or more after the All Star Game in 2025-26 min 20 games?")
    assert threshold.analysis.having[0].column == "avg_pts"
    assert threshold.analysis.having[0].op == "ge" and threshold.analysis.having[0].value == 30
    overall = ask("Most assists in a single season after the break since 2015")
    assert overall.groups == ("player", "season") and overall.calculation == "total"


def test_league_populations_preserve_season_breakdowns():
    pool = ask("How many games did a team blow a 20-point lead in each season since 2021?")
    assert pool.calculation == "distinct_games" and pool.groups == ("season",)
    qualifying, count = ask("How many teams won after trailing by 15 each year since 2023?").stages
    assert qualifying.by == ("team", "season")
    assert count.by == ("season",) and count.metrics[0].column == "team"
    scores, games, rate = ask(
        "What percentage of games did a team trail by 15 and win each season since 2023?"
    ).stages
    assert scores.by == ("team", "season", "game") and games.by == ("season", "game")
    assert rate.by == ("season",) and not scores.steps


def test_a_league_percentage_stays_pooled_when_the_breakdown_changes():
    question = "Compare pre and post break 3P% in the NBA each season since 2020"
    sample, rates = ask(question).stages
    assert sample.season == "2020-21" and sample.end_season == "2025-26"
    assert sample.subject == "team" and sample.by == ("team", "season", "all_star")
    assert sample.measures == ("total_fg3m", "total_fg3a")
    assert rates.by == ("season", "all_star") and not rates.rank
    assert rates.compute[0].args == ("fg3m", "fg3a")
    question = "League shooting splits at MSG vs TD Garden 2025-26"
    sites = ask(question)
    assert sites.stages[1].by == ("arena",)
    home, _ = refine(sites, "At home")
    assert home.stages[0].steps[-1] == Location(venue="home")
    assert home.stages[1] == sites.stages[1]
    monthly, _ = refine(home, "By month")
    assert monthly.stages[0].by == ("team", "arena", "month")
    assert monthly.stages[1].by == ("arena", "month")
    annual = ask("League average FG% by month 2025-26")
    assert annual.stages[-1].by == ("month",)
    actual = ask("League-wide true shooting percentage before and after the break 2025-26")
    assert actual.subject == "team" and actual.groups == ("all_star",)
    assert actual.calculation == "rate" and actual.metric == "ts_pct"
    (leaders,) = ask("League 3P% leaders before and after the break 2025-26").stages
    assert leaders.subject == "player" and leaders.rank.within == ("all_star",)


def test_current_range_and_separate_annual_breaks():
    since = ask("Chicago record since the All-Star break by season")
    assert since.start_date == date(2026, 2, 19) and since.end_season == "2026-27"
    assert since.groups == ("team", "season") and not since.steps
    annual = ask("Chicago record after the break each season")
    assert annual.start_date is None and annual.end_season == "2025-26"
    assert annual.groups == since.groups and annual.steps == (
        Context(field="all_star", value="after"),
    )
    qualified = ask("Players averaging 25+ after the break with at least 12 games played 2025-26")
    assert qualified == ask("Players averaging 25+ PPG after the break min 12 games 2025-26")


def test_a_game_featuring_a_comeback_can_be_won_by_either_team():
    count = ask("How many Bulls games in 2025-26 saw a team blow a double digit lead?")
    assert count.calculation == "distinct_games" and count.groups == () and not count.team_ids
    peak, outcome, games = count.steps
    assert (peak.stat, peak.min_value, outcome.wl) == ("max_lead", 10, "L")
    assert games.op == "or"
    assert {(a.side, a.ids) for a in games.conditions} == {("team", (CHI,)), ("opponent", (CHI,))}
    share = ask("What percentage of Bulls games featured a 15 point comeback 2025-26?")
    source, finals, rate = share.stages
    assert source.steps == (games,) and source.score_fields == ("max_deficit",)
    assert finals.by == ("game",) and rate.by == ()
    conditional = ask("How often did Chicago win after trailing by 15 in 2025-26?")
    assert conditional.calculation == "record" and conditional.team_ids == (CHI,)
    assert conditional.steps == (Threshold(stat="max_deficit", min_value=15),)
