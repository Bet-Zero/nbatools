"""Adjacent questions whose statistical populations, relationships or units differ."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import BOS, CHI, DAL, DEN, NYK
from nbatools.data.seasons import request_calendar
from nbatools.engine.page import Page, resolved_request
from nbatools.interpretation import Clarification, Unsupported, interpret
from nbatools.interpretation.followup import refine

PLAYERS = {"lee": 1, "miles": 2, "harper": 3, "best": 4, "travis best": 4, "dion christmas": 5}


def ask(text):
    with request_calendar(date(2026, 12, 25)):
        request, _ = interpret(text, resolver=PLAYERS.get)
    assert Page(request=resolved_request(request)).request == request
    return request


def test_opponent_quantity_average_visits_and_games():
    prefix = "in 2012-13"
    total = ask(f"Rebounds for the Bulls in Denver {prefix}")
    per = ask(f"Bulls rebounds per game in Denver {prefix}")
    assert total.model_copy(update={"calculation": "average"}) == per
    assert total.team_ids == (CHI,) and total.opponent_ids == (DEN,)
    assert total.steps[0].venue == "away" and total.calculation == "total"
    games = ask(f"Games between Denver and Chicago {prefix}")
    assert (
        games.calculation == "games" and games.team_ids == (DEN,) and games.opponent_ids == (CHI,)
    )
    record = ask(f"Denver record against Chicago {prefix}")
    assert not games.steps and record.calculation == "record"
    assert ask(f"Denver last 4 games {prefix}").calculation == "games"
    assert ask(f"Denver wins by at least 15 points {prefix}").calculation == "games"
    assert ask(f"How many wins did Denver have {prefix}?").calculation == "count"


def test_defensive_direction_and_individual_reserves():
    for direction, order in (
        ("best", "asc"),
        ("highest", "desc"),
        ("lowest", "asc"),
        ("worst", "desc"),
    ):
        q = ask(f"{direction} points allowed per game in 1998-99")
        assert (q.subject, q.metric, q.calculation, q.rank) == ("team", "opp_pts", "average", order)
    assert ask("Points scored against the Knicks per game 2010-11").team_ids == (NYK,)
    players = ask("Reserve scoring leaders 2000-01")
    assert players.subject == "player" and players.steps[0].value == "bench"
    club = ask("Chicago bench assists per game 2024-25")
    assert club.stages[0].team_ids == (CHI,) and club.stages[-1].by == ("team",)
    assert ask("Travis Best assists in 1998-99").player_ids == (4,)
    assert ask("Best three point shooters 2000-01 minimum 80 attempts").min_attempts == 80


def test_league_rates_and_rankings():
    rate = ask("How often did teams win when they made 12+ threes in 2016-17?")
    assert rate.group_by == "all" and rate.rank is None and rate.steps[0].min_value == 12
    board = ask("teams record when making 12+ threes 2016-17")
    assert board.group_by == "team" and board.steps == rate.steps
    assert ask("Who led the league in rebounds 2016-17?").calculation == "average"
    assert ask("Who led the league in total rebounds 2016-17?").calculation == "total"
    assert ask("road team record 2016-17").steps[0].venue == "away"


def test_season_rates_have_pooled_attempts_not_game_thresholds():
    rate = ask("Players shooting over 38% from three on at least 90 attempts 2011-12")
    assert not rate.steps
    (test,) = rate.analysis.having
    assert (test.column, test.op, test.value) == ("fg3_pct", "gt", 0.38)
    (floor,) = rate.analysis.minimums
    assert (floor.stat, floor.minimum) == ("fg3a", 90)
    games = ask("Lee games shooting over 38% 2011-12")
    assert games.calculation == "games" and games.steps[0].strict_min
    assert games.steps[0].stat == "fg_pct"
    opp = ask("opponent FG% against the Knicks 2011-12")
    assert opp.stages[0].team_ids == (NYK,)
    assert opp.stages[-1].compute[-1].id == "allowed_fg_pct"


def test_record_checkpoints_use_cumulative_score_then_final_outcome():
    down = ask("Bulls record when behind entering the fourth quarter 2023-24")
    a, b, margin, record = down.stages
    assert a.period == "H1" and b.period == "Q3"
    assert margin.compute[0].op == "sum" and margin.having[0].op == "lt"
    assert record.member.on == {"game": "game", "team": "team"}
    tied = ask("Bulls record when tied at halftime 2023-24")
    assert tied.stages[0].having[0].op == "eq" and len(tied.stages) == 2
    high = ask("Fewest assists by a team in a quarter 2023-24").stages[0]
    assert high.by == ("team", "game", "period") and high.rank.order == "asc"


def test_populations_before_counts_and_minimums():
    records, count = ask("How many teams lost exactly 40 games 2016-17?").stages
    assert records.having[0].column == "losses" and records.having[0].op == "eq"
    assert count.metrics[0].op == "distinct"
    a = ask("Players who averaged 22 8 6 in 2016-17")
    assert [(h.column, h.value) for h in a.analysis.having] == [
        ("avg_pts", 22),
        ("avg_reb", 8),
        ("avg_ast", 6),
    ]
    stage, count = ask("How many players averaged 8 assists 2016-17?").stages
    assert stage.having[0].column == "avg_ast" and stage.having[0].op == "ge"
    assert count.metrics[0].column == "player"
    q = ask("Did Miles average over 8 rebounds 2016-17?").stages[0]
    assert q.measures == ("avg_reb",) and q.compute[0].tests[0].op == "gt"


def test_multi_player_and_multi_competition_totals():
    separate = ask("Compare Lee and Harper 2020-21")
    assert separate.groups == ("player",) and "avg_pts" in separate.analysis.measures
    total = ask("Assists by Harper and Lee combined 2020-21")
    assert total.player_ids == (3, 1) and total.group_by == "all" and total.metric == "ast"
    assert total.calculation == "total" and not total.steps
    regular, post, added = ask("Lee career rebounds including the playoffs").stages
    assert regular.end_season == "2026-27" and post.end_season == "2025-26"
    assert added.compute[0].args == ("regular.total_reb", "post.total_reb")
    assert ask("Lee career steals").calculation == "total"
    assert ask("Lee career steals per game").calculation == "average"
    assert ask("Lee career high steals").groups == ("player", "game")


def test_numerators_and_denominators_have_independent_samples():
    player, club, share = ask("What share of Denver assists did Lee have 2018-19?").stages
    assert player.player_ids == (1,) and player.team_ids == club.team_ids == (DEN,)
    assert club.subject == "team" and not club.steps
    assert share.compute[0].args == ("individual.total_ast", "club.total_ast")
    q = ask("Lee PRA in 2023-24")
    assert q.stages[0].measures == ("avg_pts", "avg_reb", "avg_ast")
    edited, _ = refine(q, "Against the Celtics", resolver=PLAYERS.get)
    assert edited.stages[0].opponent_ids == (BOS,)
    assert edited.stages[0].compute == q.stages[0].compute
    changed, _ = refine(edited, "What about Harper?", resolver=PLAYERS.get)
    assert changed.stages[0].player_ids == (3,) and changed.stages[0].opponent_ids == (BOS,)


def test_game_history_disambiguates_the_clock():
    opener = ask("Most assists in the first 75 career games since 2004-05").stages[0]
    assert opener.season == "2004-05" and opener.window.reset == "career"
    assert opener.having[0].column == "games" and opener.having[0].value == 75
    assert opener.rank.column == "total_ast"
    assert ask("Lee apg vs Miles").season == "1996-97"
    assert ask("Lee apg vs Miles this season").season == "2026-27"
    assert ask("Lee apg in Game 6s").season_type == "Playoffs"
    assert ask("Dion Christmas points in 2013-14").player_ids == (5,)
    q = ask("Dallas record on Christmas Day 2019")
    assert q.team_ids == (DAL,) and q.start_date == q.end_date == date(2019, 12, 25)


@pytest.mark.parametrize(
    "text",
    [
        "Most points against Dallas 2020-21",
        "Players averaging 19 and 12 2018-19",
        "Best team defense 2021-22",
        "Chicago record when trailing entering halftime",
        "Harper best month 2025-26",
        "Per 48 in 2012-13",
        "Who is Miles",
        "Miles season high 2023-24",
        "Lee vs Miles vs Harper head to head",
    ],
)
def test_clarify_before_guessing(text):
    with pytest.raises(Clarification):
        ask(text)


@pytest.mark.parametrize(
    "text",
    [
        "Miami record since the All Star break 2010-11",
        "Lee points at Boston Garden 2003-04",
        "Bulls next game",
        "Miami biggest comeback",
        "Harper salary",
    ],
)
def test_specific_missing_capability(text):
    with pytest.raises(Unsupported) as exc:
        ask(text)
    assert "Could not resolve" not in str(exc.value)


def test_published_player_rating_has_no_team_or_game_filter():
    (stage,) = ask("Harper offensive rating in 2005-06").stages
    assert stage.kind == "ratings" and stage.player_ids == (3,)
    assert stage.measures == ("off_rating",)
    assert ask("Bulls offensive rating in 2005-06").subject == "team"
    for extra in ("on the road", "vs Boston", "in wins", "by month", "last 4 games"):
        with pytest.raises(Unsupported, match="full season"):
            ask(f"Harper net rating {extra} in 2005-06")


def test_game_extremes_have_distinct_owners_and_aggregation():
    player = ask("Highest scoring player game 2016-17")
    team = ask("Highest scoring team game 2016-17")
    combined = ask("What NBA game had the most points 2016-17?")
    assert combined == ask("Highest scoring NBA game 2016-17")
    assert player.subject == "player" and team.subject == "team"
    assert player.calculation == team.calculation == combined.calculation == "high"
    assert player.metric == team.metric == "pts"
    assert combined.metric == "combined_pts" and combined.groups == ("game",)
    meeting = ask("Lowest scoring game between Chicago and Denver 2016-17")
    assert meeting.team_ids == (CHI,) and meeting.opponent_ids == (DEN,)
    assert meeting.metric == "combined_pts" and meeting.calculation == "low"
    assert ask("Highest scoring game for Miles 2016-17") == ask(
        "Miles season high in points 2016-17"
    )
    with pytest.raises(Clarification, match="players or teams"):
        ask("Most total rebounds against Boston 2019-20")


def test_leader_defaults_and_numeric_direction():
    postseason = ask("Who led the playoffs in assists 2014-15?")
    assert postseason.calculation == "average" and postseason.season_type == "Playoffs"
    assert ask("Who was the league scoring leader 2014-15").calculation == "average"
    assert ask("Who led the playoffs in total assists 2014-15").calculation == "total"
    against = ask("Points per game scored against Denver 2014-15")
    assert against.team_ids == (DEN,) and against.metric == "opp_pts"
    assert ask("Best defense by PPG allowed 2014-15").rank == "asc"
    assert ask("Which teams gave up the most PPG 2014-15").rank == "desc"
    assert ask("Points per game against top 7 defenses 2014-15").stages[0].rank.top == 7


def test_followup_edits_frequency_denominator_without_moving_the_event():
    initial = ask("How often did Lee have 8 assists 2016-17")
    q = initial
    for edit in (
        "What about Miles?",
        "Against Chicago",
        "In the playoffs",
        "When he scored 28+",
        "By month",
    ):
        q, _ = refine(q, edit, resolver=PLAYERS.get)
        assert Page(request=resolved_request(q)).request == q
    games, frequency = q.stages
    assert games.player_ids == (2,) and games.opponent_ids == (CHI,)
    assert games.season_type == "Playoffs" and games.season == "2016-17"
    assert games.steps[0].stat == "pts" and games.steps[0].min_value == 28
    assert games.by == ("player", "month", "game") and frequency.by == ("player", "month")
    assert games.compute == initial.stages[0].compute
    assert frequency.compute == initial.stages[1].compute
    q, _ = refine(q, "When he scored 34+", resolver=PLAYERS.get)
    assert len(q.stages[0].steps) == 1 and q.stages[0].steps[0].min_value == 34


def test_rating_followups_preserve_publication_scope():
    q = ask("Miles defensive rating 2010-11")
    q, _ = refine(q, "What about Harper?", resolver=PLAYERS.get)
    q, _ = refine(q, "In the playoffs", resolver=PLAYERS.get)
    assert q == ask("Harper defensive rating in the playoffs 2010-11")
    for edit in ("Against Chicago", "By month", "When he scored 19+"):
        with pytest.raises(Unsupported, match="full season"):
            refine(q, edit, resolver=PLAYERS.get)


def test_minutes_shorthand_preserves_club_venue_and_single_measure():
    (stage,) = ask("Miles per 48 vs Denver at home in 2012-13").stages
    assert stage.player_ids == (2,) and stage.opponent_ids == (DEN,)
    assert stage.steps[0].venue == "home"
    assert all(test.args[1] == "total_minutes" for test in stage.compute[::2])
    assert {test.id for test in stage.compute[1::2]} == {
        f"{key}_per_48" for key in ("pts", "reb", "ast", "stl", "blk", "tov")
    }
    assert ask("Miles per 36 at home in 2012-13").stages[0].steps[0].venue == "home"
    (one,) = ask("Miles rebounds per 48 in 2012-13").stages
    assert one.measures == ("total_reb", "total_minutes")
    with pytest.raises(Clarification):
        ask("Per 36 leaders 2012-13")


@pytest.mark.parametrize(
    ("short", "explicit"),
    [
        ("How many assists per 36 did Lee average", "Lee assists per 36 minutes"),
        ("How many rebounds per 48 does Miles average", "Miles rebounds per 48 minutes"),
        ("Points per 36 for Harper", "Harper points per 36 minutes"),
    ],
)
def test_scaled_measure_before_a_named_player(short, explicit):
    assert ask(short + " in 2024-25") == ask(explicit + " in 2024-25")


def test_absence_comparison_preserves_participant_side_and_reference():
    from nbatools.interpretation.plans import verify_meaning

    text = "Lee assists against Denver with and without opponent Harper 2018-19"
    q = ask(text)
    out, played, delta = q.stages
    assert out.opponent_ids == played.opponent_ids == (DEN,)
    assert out.steps[0].state == "missed" and played.steps[0].state == "with"
    assert out.steps[0].side == played.steps[0].side == "opponent"
    assert delta.compute[0].args == ("played.avg_ast", "out.avg_ast")
    for modification in [
        {"opponent_ids": (DAL,)},
        {"steps": (played.steps[0].model_copy(update={"side": "team"}),)},
    ]:
        changed = q.model_copy(
            update={"stages": (out, played.model_copy(update=modification), delta)}
        )
        with pytest.raises(Clarification):
            verify_meaning(text, changed)
    with pytest.raises(Clarification, match="all meetings"):
        ask("Lee assists against Denver vs when Harper was out 2018-19")


def test_combined_counts_and_monthly_extremes_preserve_their_units():
    (rate,) = ask("Fewest assists plus rebounds per game minimum 40 games in 2011-12").stages
    assert rate.measures == ("avg_ast", "avg_reb") and rate.rank.order == "asc"
    assert rate.minimums[0].minimum == 40
    (total,) = ask("Total PRA leaders 2011-12").stages
    assert total.measures == ("total_pts", "total_reb", "total_ast")
    (game,) = ask("Miles highest PRA in a game 2011-12").stages
    assert game.rank.top == 1 and game.by == ("player", "game")
    assert game.measures == total.measures and game.player_ids == (2,)
    with pytest.raises(Clarification):
        ask("Lee total PRA per game 2011-12")
    per = ask("Harper best scoring month by PPG 2011-12")
    assert per.groups == ("player", "month") and per.calculation == "average"
    assert per.limit == 1 and per.include_ties
    assert ask("Which month did Harper score the most points in 2011-12?") == per.model_copy(
        update={"calculation": "total"}
    )
    (monthly,) = ask("Highest assists per game in a month min 9 games 2011-12").stages
    assert monthly.minimums[0].by == ("player", "month")


def test_named_league_positions_retain_peers_and_allow_context_changes():
    req = ask("Where did Miles rank in total assists in 2011-12 min 35 games?")
    (stage,) = req.stages
    assert not stage.player_ids and stage.rank.focus_id == 2 and stage.rank.column == "total_ast"
    assert stage.minimums[0].minimum == 35
    for change in ("What about Harper?", "Against Boston", "By month"):
        req, _ = refine(req, change, resolver=PLAYERS.get)
    (stage,) = req.stages
    assert stage.opponent_ids == (BOS,) and stage.rank.focus_id == 3 and not stage.player_ids
    assert stage.rank.within == ("month",) and stage.by == ("player", "month")
    (defense,) = ask("Dallas defense ranking by points allowed 2011-12").stages
    assert defense.rank.order == "asc" and defense.rank.focus_id == DAL and not defense.team_ids
    team = ask("Chicago offense rank by offensive rating 2011-12")
    alternate, _ = refine(team, "What about Denver?", resolver=PLAYERS.get)
    assert alternate == ask("Denver offensive rating ranking 2011-12")
    assert ask("Best offense by points per game 2011-12").subject == "team"
    assert ask("Rank Lee and Miles by points per game 2011-12").player_ids == (1, 2)


def test_threshold_defaults_are_visible_and_exact_limits_stay_exact():
    def read(text):
        return interpret(text + " in 2019-20", resolver=PLAYERS.get)

    rate, notes = read("How often did Miles shoot 45%")
    assert rate.stages[0].compute[0].tests[0].op == "ge"
    assert any("at least" in note for note in notes)
    exact, notes = read("How often did Miles shoot exactly 45%")
    assert exact.stages[0].compute[0].tests[0].op == "eq"
    assert not any("at least" in note for note in notes)
    margin, notes = read("Teams record when making 4 more threes")
    assert margin.matchup.margin == 4 and not margin.matchup.exact_margin
    assert any("at least 4" in note for note in notes)
    exact, notes = read("Teams record when making exactly 4 more threes")
    assert exact.matchup.exact_margin
    assert not any("at least" in note for note in notes)
