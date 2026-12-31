"""Minimal pairs for ordinary questions. No ledger or game files required."""

from datetime import date

import pytest

from nbatools.data.identity.alignment import BOS, CHI, DAL, DEN, GSW, LAL, NYK
from nbatools.data.seasons import request_calendar
from nbatools.interpretation import Clarification, Unsupported, translate
from nbatools.interpretation.followup import refine

PEOPLE = {
    "lebron james": 1,
    "lebron": 1,
    "luka": 2,
    "tatum": 3,
    "curry": 4,
    "best": 5,
    "travis best": 5,
    "high": 6,
    "head": 7,
    "luther head": 7,
    "kevin love": 8,
    "love": 8,
    "first": 9,
    "low": 10,
}


def ask(question):
    with request_calendar(date(2026, 12, 12)):
        return translate(question, resolver=PEOPLE.get)


@pytest.mark.parametrize(
    "question,team,other,metric,mode",
    [
        ("How many points did the Lakers score on the Celtics", LAL, BOS, "pts", "total"),
        ("How many games did the Lakers play the Celtics", LAL, BOS, "pts", "count"),
        ("How many times did Boston face LA Lakers", BOS, LAL, "pts", "count"),
        ("How many games did the Knicks and Bulls play each other", NYK, CHI, "pts", "count"),
        ("How many meetings between Denver and Dallas", DEN, DAL, "pts", "count"),
        ("How many points did the Celtics allow against the Lakers", BOS, LAL, "opp_pts", "total"),
        ("Bulls total rebounds against New York", CHI, NYK, "reb", "total"),
    ],
)
def test_directional_relationship(question, team, other, metric, mode):
    q = ask(question + " in 2025-26")
    assert (q.subject, q.groups, q.team_ids, q.opponent_ids) == (
        "team",
        ("team",),
        (team,),
        (other,),
    )
    assert (q.season, q.metric, q.calculation, q.steps) == ("2025-26", metric, mode, ())


@pytest.mark.parametrize(
    "question,team,other",
    [
        ("Lakers record in Denver", LAL, DEN),
        ("Boston record at the Knicks", BOS, NYK),
        ("CHI @ BOS record", CHI, BOS),
    ],
)
def test_arena_is_an_opponent_and_venue(question, team, other):
    q = ask(question + " 2025-26")
    assert (q.team_ids, q.opponent_ids, q.calculation) == ((team,), (other,), "record")
    assert [s.venue for s in q.steps] == ["away"]


def test_comparisons_membership_and_presence_are_distinct():
    q = ask("Compare the Warriors vs Celtics PPG in 2025-26")
    assert q.team_ids == (GSW, BOS) and not q.opponent_ids
    q = ask("Curry PPG for Golden State against Boston")
    assert q.player_ids == (4,) and q.team_ids == (GSW,) and q.opponent_ids == (BOS,)
    assert ask("Warriors record with and without Curry").split_by_player == 4
    assert ask("Curry record with Tatum").steps[0].side == "team"
    assert ask("Curry record against Tatum").steps[0].side == "opponent"


@pytest.mark.parametrize(
    "question", ["LeBron James career high", "Luka season high 2025-26", "season low Tatum"]
)
def test_extreme_needs_a_statistic(question):
    with pytest.raises(Clarification, match="statistic"):
        ask(question)


@pytest.mark.parametrize(
    "question,pid,metric,rank,season",
    [
        ("career high LeBron James points", 1, "pts", "desc", "1996-97"),
        ("Travis Best career-high assists", 5, "ast", "desc", "1996-97"),
        ("season low Kevin Love rebounds 2017-18", 8, "reb", "asc", "2017-18"),
        ("Luther Head points season high 2006-07", 7, "pts", "desc", "2006-07"),
    ],
)
def test_extremes_rank_actual_games(question, pid, metric, rank, season):
    q = ask(question)
    assert q.player_ids == (pid,) and q.groups == ("player", "game")
    assert (q.season, q.metric, q.rank, q.limit, q.include_ties, q.calculation) == (
        season,
        metric,
        rank,
        1,
        True,
        "total",
    )


def test_ranking_words_win_only_in_grammar_positions():
    (board,) = ask("best assist to turnover ratio 2000-01 min 50 games").stages
    assert board.player_ids is None and board.minimums[0].minimum == 50
    assert board.compute[0].args == ("total_ast", "total_tov") and board.rank.order == "desc"
    (reverse,) = ask("lowest turnovers to assists ratio 2001-02 min 25 games").stages
    assert reverse.rank.order == "asc" and reverse.compute[0].args == ("total_tov", "total_ast")
    (player,) = ask("Travis Best AST/TO 2000-01").stages
    assert player.player_ids == (5,) and player.rank is None
    assert ask("Best PPG 2000-01").player_ids is None


@pytest.mark.parametrize(
    "question,role,metric,op",
    [
        ("Lakers bench points", "bench", "pts", "mean"),
        ("Lakers total bench rebounds", "bench", "reb", "sum"),
        ("Lakers starter assists per game", "starter", "ast", "mean"),
    ],
)
def test_role_uses_team_games(question, role, metric, op):
    players, games, result = ask(question + " 2025-26").stages
    assert players.team_ids == (LAL,) and players.steps[0].value == role
    assert players.by == ("player", "team", "game") and players.measures == ("total_" + metric,)
    assert games.by == ("team", "game") and games.metrics[0].op == "sum"
    assert result.by == ("team",) and result.metrics[-1].op == op
    assert ask("Luka points off the bench").groups == ("player",)


def test_finals_winner_and_individual_postseason_games():
    q = ask("Who won the 2025-26 finals?")
    assert q == ask("Which team won the NBA Finals in 2026?")
    assert (q.season_type, q.subject, q.groups) == ("Playoffs", "team", ("team",))
    assert [s.value for s in q.steps[:2]] == ["Finals", "clincher"]
    assert q.steps[-1].wl == "W"
    assert ask("Tatum points in Finals wins 2024").subject == "player"


def test_defense_and_game_scoring_have_different_grains():
    q = ask("fewest points allowed 2025-26")
    assert q == ask("Which team allowed the fewest points in 2025-26?")
    assert (q.subject, q.metric, q.rank, q.calculation) == ("team", "opp_pts", "asc", "average")
    assert ask("most total points allowed 2025-26").calculation == "total"
    game = ask("Most combined points in a game")
    assert (game.subject, game.groups, game.metric, game.limit) == (
        "team",
        ("game",),
        "combined_pts",
        1,
    )
    assert ask("Most points in a game").groups == ("player",)


def test_first_and_last_keep_order_and_qualifiers():
    (stage,) = ask("How many times did Curry score 30+ in his first ten wins in 2024-25?").stages
    assert stage.steps[0].wl == "W" and stage.window.size == 10 and stage.window.mode == "first"
    assert stage.window.after[0].min_value == 30 and stage.measures == ("games",)
    (opening,) = ask("Boston record in their first 5 road games in 2025-26").stages
    assert opening.steps[0].venue == "away" and opening.measures == ("wins", "losses", "win_pct")
    assert ask("Luka rebounds last 8 games").steps[0].last == 8
    assert ask("Curry points last night").start_date == date(2026, 12, 11)


def test_scoreboard_keeps_both_sides_and_the_calendar_day():
    board = ask("Last night's scores")
    assert board == ask("Show the NBA scores from last night") == ask("Scores on 2026-12-11")
    (games,) = board.stages
    assert games.by == ("game", "team", "opponent") and games.steps[0].wl == "W"
    assert games.measures == ("total_pts", "total_opp_pts")
    assert games.start_date == games.end_date == date(2026, 12, 11)
    (pair,) = ask("Lakers vs Boston score in 2025-26").stages
    assert pair.team_ids == (LAL,) and pair.opponent_ids == (BOS,) and not pair.steps
    assert ask("Luka points this postseason") == ask("Luka points this season in the playoffs")


def test_winner_may_be_either_side_of_the_named_matchup():
    (stage,) = ask("Who won the Lakers vs Celtics game last night?").stages
    assert stage.subject == "team" and stage.steps[-1].wl == "W"
    for condition, team in zip(stage.steps[:2], (LAL, BOS), strict=True):
        assert condition.op == "or"
        assert {s.side for s in condition.conditions} == {"team", "opponent"}
        assert all(s.ids == (team,) for s in condition.conditions)
    assert ask("Who lost the Lakers game last night?").stages[0].steps[-1].wl == "L"
    assert ask("Who won on December 11 2026?") == ask("Last night's scores")
    assert ask("Who beat Boston?") == ask("Which teams won against Boston?")
    assert ask("Who wins the most games?") == ask("Who won the most games?")
    with pytest.raises(Clarification):
        ask("Who won the game last night?")
    with pytest.raises(Clarification):
        ask("Who won the most assists?")


def test_roster_and_opposition_readings_of_on():
    roster = ask("Who had the most points on the Celtics?")
    assert roster.team_ids == (BOS,) and not roster.opponent_ids
    facing = ask("Which team scored the most points on Boston?")
    assert facing.opponent_ids == (BOS,) and not facing.team_ids
    assert facing.calculation == "total" and facing.rank == "desc"
    with pytest.raises(Clarification, match="for this team or against"):
        ask("Who scored the most points on the Celtics?")


def test_shooting_and_scoring_conditions_bind_to_the_actor():
    assert ask("Luka APG when he scores 30+") == ask("Luka APG when he scored 30+ points")
    (step,) = ask("Luka assists when his team shoots over 50% from the field").steps
    assert (step.owner, step.stat, step.min_value, step.strict_min) == ("team", "fg_pct", 0.5, True)
    (step,) = ask("Boston record when they shot 40% or better from three").steps
    assert (step.stat, step.min_value, step.strict_min) == ("fg3_pct", 0.4, False)


def test_qualifying_defense_and_measured_offense_have_independent_owners():
    count = ask("How many games did the Knicks allow 110+ points?")
    assert count.team_ids == (NYK,) and count.calculation == "count"
    assert count.steps[0].owner == "opponent" and count.steps[0].min_value == 110
    assert ask("Lakers record when they held opponents to under 100 points") == ask(
        "Lakers record allowing under 100"
    )
    source, _ = ask("How often did Boston allow under 100?").stages
    assert not source.steps and source.measures == ("total_opp_pts",)
    source, _ = ask("How often did Boston score 110+ when they allowed under 100?").stages
    assert source.steps[0].owner == "opponent" and source.measures == ("total_pts",)
    (shot,) = ask("Denver record when they shot better than 50 percent from the field").steps
    assert shot.stat == "fg_pct" and shot.min_value == 0.5 and shot.strict_min
    board = ask("Who shot the highest 3-point percentage minimum 100 attempts?")
    assert (board.metric, board.rank, board.min_attempts) == ("fg3_pct", "desc", 100)


def test_nonadjacent_seasons_are_two_samples():
    a, b, difference = ask("Compare Curry PPG in 2015-16 vs 2020-21").stages
    assert (a.season, b.season) == ("2015-16", "2020-21")
    assert a.player_ids == b.player_ids == (4,) and a.measures == b.measures == ("avg_pts",)
    assert difference.compute[0].args == ("after.avg_pts", "before.avg_pts")


@pytest.mark.parametrize(
    "words",
    [
        "What about Tatum?",
        "Against the Celtics",
        "In the playoffs",
        "When he scored 30+",
        "By month",
    ],
)
def test_followups_keep_other_slots(words):
    original = ask("Luka APG in home wins against Chicago 2024-25")
    q, _ = refine(original, words, resolver=PEOPLE.get)
    assert q.steps[:2] == original.steps and q.metric == "ast" and q.season == "2024-25"
    assert q.player_ids == ((3,) if words.startswith("What") else (2,))
    assert q.opponent_ids == ((BOS,) if words.startswith("Against") else (CHI,))
    assert q.season_type == ("Playoffs" if words.startswith("In") else "Regular Season")
    assert q.groups == (("player", "month") if words.startswith("By") else ("player",))
    if words.startswith("When"):
        assert q.steps[-1].stat == "pts" and q.steps[-1].min_value == 30


@pytest.mark.parametrize(
    "question,kind",
    [
        ("Tatum and Curry combined points", Unsupported),
        ("Luka points except on Tuesdays", Unsupported),
        ("Curry PPG while injured", Unsupported),
        ("Lakers record with LeBron on the court", Unsupported),
        ("Tatum career high PPG", Clarification),
        ("Lakers record at Boston at home", Clarification),
        ("Curry points in the playoffs and regular season", Clarification),
    ],
)
def test_material_constraints_never_disappear(question, kind):
    with pytest.raises(kind):
        ask(question)


def test_role_condition_qualifies_the_game_after_combining_the_credits():
    players, sums, teams = ask("Lakers record when their bench scores 30+").stages
    assert players.steps[0].value == "bench" and len(players.steps) == 1
    assert sums.by == ("team", "game") and sums.having[0].value == 30 and sums.having[0].op == "ge"
    assert teams.subject == "team" and teams.measures == ("wins", "losses", "win_pct")
    assert teams.member.on == {"team": "team", "game": "game"}
    assert ask("Top 5 bench scorers").groups == ("player",)
    a, b, c = ask("Lakers starters vs bench points").stages
    assert "role" in a.by and "role" in b.by and c.by == ("team", "role")
    assert ask("Lakers bench scoring 2025-26") == ask("Lakers bench PPG in 2025-26")


def test_grouped_frequency_keeps_the_games_below_the_threshold():
    players, sums, frequency = ask("How often did the Knicks starters have 20+ assists?").stages
    assert players.team_ids == (NYK,) and players.steps[0].value == "starter"
    assert not sums.having and sums.by == ("team", "game")
    assert sums.compute[0].tests[0].column == "ast" and sums.compute[0].tests[0].value == 20
    assert frequency.by == ("team",) and frequency.compute[0].args == (
        "matching_games",
        "eligible_games",
    )
    assert ask("Most bench steals").stages[-1].rank.column == "total_stl"
    assert ask("Bench threes made per game").stages[-1].rank.column == "avg_fg3m"
    assert ask("Who led the bench in steals?").groups == ("player",)


def test_followup_replaces_a_single_condition_and_preserves_nested_logic():
    q = ask("Luka APG in home wins when he scored 20+")
    changed = refine(q, "when he scores 30+")[0]
    assert len(changed.steps) == len(q.steps)
    assert changed.steps[:-1] == q.steps[:-1] and changed.steps[-1].min_value == 30
    for previous, words in [
        ("Luka APG when he scored exactly 20", "When he scored 30+"),
        ("Luka APG when he scored less than 20", "When he scored 30+"),
        ("Luka APG in his last 10 games", "When he scored 30+"),
        ("Luka APG in his last 10 games", "Against Boston"),
        ("Luka APG in games with 10+ points or 10+ rebounds", "When he scored 30+"),
        ("Luka APG with Tatum", "What about Tatum?"),
        ("Luka PPG in December 2025", "In the playoffs"),
        ("Luka APG against the Knicks and Celtics", "Against the Bulls"),
        ("Luka PPG", "What about Best?"),
    ]:
        with pytest.raises(Clarification):
            refine(ask(previous), words, resolver=PEOPLE.get)


def test_season_pair_preserves_unit_order_and_floor():
    q = ask("Compare Luka total assists in 2025-26 and 2023-24 minimum 20 games")
    a, b, c = q.stages
    assert a.season == "2025-26" and b.season == "2023-24"
    assert (
        a.measures == b.measures == ("total_ast",)
        and a.minimums[0].minimum == b.minimums[0].minimum == 20
    )
    assert c.compute[0].args == ("after.total_ast", "before.total_ast")
    assert ask("Tatum 2020-21 PPG vs 2023-24") == ask("Tatum 2020-21 vs 2023-24 points per game")
    assert (
        ask("Luka stats in his first 5 games").stages[0].measures
        == ask("Luka stats").analysis.measures
    )


def test_team_actions_and_sides():
    assert ask("Boston and Chicago head to head record") == ask("Boston record against Chicago")
    assert ask("How many times did Boston and Chicago play?") == ask(
        "How many games did Boston play Chicago?"
    )
    separate = ask("How many games did Boston and Chicago each play?")
    assert separate.team_ids == (BOS, CHI) and not separate.opponent_ids
    assert separate.calculation == "count" and separate.groups == ("team",)
    assert ask("How many games did the Lakers beat Denver?").steps[0].wl == "W"
    assert ask("What did the Bulls score last night?") == ask("Chicago total points yesterday")
    assert ask("Which team allowed the fewest points?") == ask("Who gave up the fewest points?")
    assert ask("Who won game 5 of the 2026 finals").subject == "team"
    assert ask("Who won the playoffs in 2026?") == ask("Who won the NBA Finals in 2026?")
    assert ask("Who won the most games?").subject == "team"
    assert ask("Which player won the most games?").subject == "player"
    (condition,) = ask("Celtics record when allowing less than 100 points").steps
    assert condition.owner == "opponent" and condition.max_value == 100 and condition.strict_max
    shots = ask("Denver record when shooting 40% from three and 50% from the field").steps
    assert [(s.stat, s.min_value) for s in shots] == [("fg3_pct", 0.4), ("fg_pct", 0.5)]


@pytest.mark.parametrize(
    "question",
    [
        "Lakers record in Denver against the Bulls",
        "Lakers PPG with",
        "Who has the best defense?",
        "Lakers and Celtics combined points",
        "Luka points in Boston",
        "Knicks Bulls record",
        "When he scored 30+",
        "Who won?",
        "What about Tatum?",
        "Against the Celtics",
        "Lakers bench record",
    ],
)
def test_incomplete_or_ambiguous(question):
    with pytest.raises(Clarification):
        ask(question)


@pytest.mark.parametrize(
    "question",
    [
        "Who won the 2025-26 Finals MVP?",
        "Lakers record when LeBron was injured",
        "Lakers bench usage rate in their last 5 games",
        "Lakers bench margin 2025-26",
        "LeBron and Luka combined points",
    ],
)
def test_unsupported_operations(question):
    with pytest.raises(Unsupported):
        ask(question)


# Rotate each abbreviation through both sides, including WAS as a verb
# and MIN as a minimum. The expected franchise IDs come from alignment.
CODES = (
    "ATL BOS CLE NOP CHI DAL DEN GSW HOU LAC LAL MIA MIL MIN BKN NYK ORL "
    "IND PHI PHX POR SAC SAS OKC TOR UTA MEM WAS DET CHA"
).split()


@pytest.mark.parametrize("club,other", list(zip(CODES, CODES[-1:] + CODES[:-1], strict=True)))
def test_shorthand_keeps_both_sides(club, other):
    from nbatools.data.identity import alignment

    for words, measure, operation, away in [
        (f"How many points did {club} score on {other}", "pts", "total", False),
        (f"How many games did {club} play {other}", "pts", "count", False),
        (f"{club} record in {other}", "pts", "record", True),
        (f"{club} vs {other} points per game", "pts", "average", False),
        (f"How many games have {club} and {other} played", "pts", "count", False),
        (f"{club} @ {other} record", "pts", "record", True),
        (f"{club} PPG vs {other}", "pts", "average", False),
        (f"How many points did {club} give up to {other}", "opp_pts", "total", False),
        (f"{club} H2H {other} record", "pts", "record", False),
        (f"What was {club} record against {other}", "pts", "record", False),
    ]:
        q = ask(f"{words} in 2025-26")
        assert (q.subject, q.groups, q.metric, q.calculation) == (
            "team",
            ("team",),
            measure,
            operation,
        ), words
        assert q.team_ids == (getattr(alignment, club),) and q.opponent_ids == (
            getattr(alignment, other),
        ), words
        assert [s.venue for s in q.steps] == (["away"] if away else []), words


def test_game_events_and_unqualified_extremes():
    assert ask("Luka most points in 2025-26") == ask("Highest scoring game by Luka in 2025-26")
    assert ask("Luka high in points") == ask("Luka highest scoring game")
    q = ask("Lakers worst loss 2025-26")
    assert q.groups == ("team", "game") and q.metric == "margin" and q.rank == "asc"
    assert q.steps[0].wl == "L"
    (s,) = ask("Most points in a game without OT").steps
    assert s.stat == "overtimes" and s.min_value == s.max_value == 0
    winner = ask("Who won last night?")
    assert winner.subject == "team" and winner.start_date == winner.end_date == date(2026, 12, 11)
    assert winner.steps[0].wl == "W"
    for query in [
        "Luka high",
        "Lakers best game",
        "What was the score last night?",
        "Luka points allowed",
        "Lakers record when shooting 5 from 3",
    ]:
        with pytest.raises(Clarification):
            ask(query)


def test_multi_season_opening_windows_and_units():
    (sample,) = ask("Luka points in his first 5 career games").stages
    assert sample.window.reset == "career" and sample.window.size == 5
    (split,) = ask("Luka assists in his first 5 games of each season").stages
    assert split.window.reset == "season" and split.by == ("player", "season")
    (log,) = ask("List Luka steals in his first 5 games").stages
    assert "total_stl" in log.measures and "game" in log.by
    assert ask("Most bench points").stages[-1].metrics[-1].op == "sum"
    assert ask("Most bench points per game").stages[-1].metrics[-1].op == "mean"
    best = ask("Lakers most bench points in a game").stages[-1]
    assert best.rank.top == 1 and best.by == ("team", "game")


def test_meetings_require_the_same_side_or_the_opposing_side():
    against = ask("How many times did Luka and LeBron play each other?")
    together = ask("How many games did Luka and LeBron play together?")
    for q, side in [(against, "opponent"), (together, "team")]:
        assert q.calculation == "count" and q.player_ids == (2,)
        assert q.steps[0].player_id == 1 and q.steps[0].side == side
    assert ask("Lakers record with LeBron compared to without him").split_by_player == 1
    assert ask("Bulls wins and losses against Boston") == ask("Chicago record vs Boston")
    assert ask("Luka record when scoring in double figures") == ask(
        "Luka record when he scores 10+"
    )


def test_opposing_boxes_preserve_the_defenders_sample_and_the_rate_denominator():
    q = ask("Lakers 3P% allowed in road wins against the Celtics in 2025-26 min 20 attempts")
    defense, offense, summary = q.stages
    assert defense.team_ids == (LAL,) and defense.opponent_ids == (BOS,)
    assert defense.steps[0].venue == "away" and defense.steps[1].wl == "W"
    assert offense.team_ids == (BOS,) and offense.opponent_ids == (LAL,)
    assert offense.member.on == {"game": "game", "opponent": "team"}
    assert summary.by == ("opponent",) and summary.compute[0].args == ("fg3m", "fg3a")
    assert summary.having[0].column == "fg3a" and summary.having[0].value == 20
    assert ask("Which team allowed the fewest threes?").stages[-1].rank.order == "asc"
    assert ask("Who gave up the most assists?").stages[-1].rank.order == "desc"


def test_equivalent_wording_keeps_the_direction_and_units():
    assert ask("Who were the 2025-26 champions?") == ask("2025-26 NBA Finals winner")
    loser = ask("Who lost the 2025-26 finals?")
    assert loser.steps[1].side == "opponent" and loser.steps[-1].wl == "L"
    assert ask("How many points per game did New York allow?") == ask("Knicks opponent PPG")
    assert ask("Most points scored by both teams in a game") == ask("Highest combined score")
    assert ask("Luka PPG on the road vs at home").groups == ("player", "venue")
    before, after, diff = ask("Luka PPG in the playoffs vs the regular season").stages
    assert (before.season_type, after.season_type) == ("Playoffs", "Regular Season")
    assert diff.compute[0].args == ("regular.avg_pts", "post.avg_pts")
    assert ask("Lakers record when they scored 30+ bench points") == ask(
        "Lakers record with at least 30 bench points"
    )
    assert ask("How many times did the Lakers bench score 30+") == ask(
        "How many games did the Lakers bench score 30+"
    )


def test_role_shooting_floors_use_pooled_attempts_and_team_dates():
    a, b, c = ask("Lakers bench FG% 2025-26 min 2000 attempts").stages
    assert a.season == "2025-26" and not a.minimums
    assert a.measures == ("total_fgm", "total_fga")
    assert b.by == ("team", "game") and c.compute[0].args == ("fgm", "fga")
    assert c.having[0].column == "fga" and c.having[0].value == 2000
    schedule, players, _, rate = ask(
        "Lakers bench field goal percentage in their last 5 games"
    ).stages
    assert schedule.subject == "team" and schedule.window.size == 5
    assert not players.window and players.member.stage == schedule.name
    assert rate.compute[0].op == "ratio"
    assert ask("Lakers 2025-26 bench points") == ask("Lakers bench points 2025-26")
    assert ask("Luka APG in games with 30 min 2025-26").steps[0].stat == "minutes"


def test_relationship_word_order_and_abbreviations():
    assert ask("In Denver what was the Lakers record?") == ask("Lakers record in Denver")
    assert ask("How many times did Boston and Chicago meet?") == ask(
        "How many games have BOS & CHI played?"
    )
    assert ask("Lakers record w/ & w/o LeBron") == ask("Lakers record with and without LeBron")


def test_appearance_count_frequency_and_streak_are_different_operations():
    count = ask("How many games did Luka score 30+?")
    source, rate = ask("How often does Luka score 30+?").stages
    streak = ask("Luka longest streak of 30+ point games")
    assert count.calculation == "count" and not count.sequence
    assert streak.sequence == "longest" and streak.steps == count.steps
    assert not source.steps and source.compute[0].tests[0].value == 30
    assert rate.compute[0].args == ("matching_games", "eligible_games")


def test_ratio_shorthand_and_identity_evidence():
    expected = ask("best assist to turnover ratio 2000-01 min 50 games")
    assert ask("Who had the best assist-turnover ratio in 2000-01 min 50 games?") == expected
    assert ask("Who has the best AST to TO ratio 2000-01 min 50 games") == expected
    (top,) = ask("Top 5 players with the best AST/TO in 2000-01 minimum 50 games").stages
    assert top.player_ids is None and top.rank.top == 5 and top.rank.column == "ratio"
    with pytest.raises(Clarification):
        ask("Best career high points")
    assert ask("Travis Best career high points").player_ids == (5,)
    assert ask("Kevin Love APG in games where he scores over 30 without OT") == ask(
        "Kevin Love APG in games with over 30 points and no overtime"
    )
