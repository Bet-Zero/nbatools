import pytest

from nbatools.data.identity.alignment import BOS, MIA, NYK
from nbatools.engine import PlayerGameRequest
from nbatools.interpretation import Clarification, Unsupported, translate


def ask(text):
    return translate(text, resolver={"luka": 1, "jokic": 2}.get)


@pytest.mark.parametrize(
    ("intent", "sequence", "minimum", "outcome"),
    [
        ("longest winning streak", "longest", 1, "W"),
        ("current losing streak", "current", 1, "L"),
        ("winning runs of at least 3 games", "runs", 3, "W"),
        ("how many 5-game winning streaks", "run_count", 5, "W"),
        ("how many losing streaks of 3 or more games", "run_count", 3, "L"),
    ],
)
def test_maximal_runs_and_counts(intent, sequence, minimum, outcome):
    assert ask(f"2012-13 Miami {intent}") == PlayerGameRequest(
        season="2012-13",
        season_type="Regular Season",
        subject="team",
        team_ids=[MIA],
        steps=[{"wl": outcome}],
        sequence=sequence,
        metric="pts",
        calculation="count",
        minimum=minimum,
    )


def test_player_streak_with_separate_event_conditions():
    q = ask("Luka longest streak of 30+ points and 8+ assists in 2025–26")
    assert q.sequence == "longest" and q.player_ids == (1,)
    assert [(s.stat, s.min_value) for s in q.steps] == [("pts", 30), ("ast", 8)]
    q = ask("Jokic current triple-double streak")
    assert q.sequence == "current" and q.steps[0].stat == "triple_double"
    q = ask("Who had the most consecutive games with 10+ rebounds?")
    assert q.sequence == "longest" and q.rank == "desc" and q.subject == "player"
    q = ask("What team has the longest active winning streak?")
    assert q.sequence == "current" and q.rank == "desc" and q.subject == "team"


def test_rolling_stretches_have_rank_width_and_overlap():
    q = ask("2012–13 Miami best 3-game scoring stretches in wins, non-overlapping")
    assert (q.sequence, q.width, q.overlap) == ("rolling", 3, False)
    assert q.rank == "desc" and q.calculation == "total" and q.steps[0].wl == "W"
    q = ask("Luka lowest PPG over a rolling 5-game window")
    assert q.width == 5 and q.rank == "asc" and q.calculation == "average" and q.overlap
    q = ask("Jokic top 5 ten-game stretches by total assists")
    assert q.width == 10 and q.limit == 5 and q.metric == "ast" and q.rank == "desc"


@pytest.mark.parametrize(
    "words",
    [
        "longest streak",
        "winning streak",
        "best five-game stretch",
        "how many current 30+ point streaks",
        "best five-game points stretch during a 10-game streak",
    ],
)
def test_incomplete_sequences(words):
    with pytest.raises((Clarification, Unsupported)):
        ask("Luka " + words)


def test_qualifying_event_and_outer_sample_window_retain_order():
    q = ask("Luka 30+ in his last ten")
    assert [s.model_dump(exclude_defaults=True) for s in q.steps] == [
        {"last": 10},
        {"stat": "pts", "min_value": 30},
    ]
    q = ask("Luka last ten 30+ point games")
    assert [s.model_dump(exclude_defaults=True) for s in q.steps] == [
        {"stat": "pts", "min_value": 30},
        {"last": 10},
    ]
    q = ask("How many times did Luka score over 30 points in his last five home wins?")
    assert q.steps[0].venue == "home" and q.steps[1].wl == "W"
    assert q.steps[2].last == 5 and q.steps[3].stat == "pts" and q.steps[3].strict_min
    q = ask("Luka last five wins with at least 10 assists")
    assert q.steps[0].wl == "W" and q.steps[1].stat == "ast" and q.steps[2].last == 5
    q = ask("Jokic PPG in his last 4 triple-double games")
    assert q.steps[0].stat == "triple_double" and q.steps[1].last == 4
    assert ask("Jokic total assists in his last game").steps[0].last == 1


def test_window_game_grain_is_not_an_attempt_floor_or_calendar_period():
    q = ask("Luka 3P% in his last 5 home games with 7+ threes attempted")
    assert q.min_attempts is None and q.steps[0].venue == "home"
    assert q.steps[1].stat == "fg3a" and q.steps[2].last == 5
    original = ask("Luka 3P% in his last 5 original home games with 7+ threes attempted")
    assert original.steps == (q.steps[0], q.steps[2], q.steps[1])
    with pytest.raises(Clarification):
        ask("Luka PPG in his last 5 games and his last 10 wins")


def steps(text):
    return [s.model_dump(exclude_defaults=True) for s in ask(text).steps]


def test_question_about_an_opening_window_tests_its_games_after_the_cut():
    road = {"venue": "away"}
    last = {"last": 8}
    assert steps("How many points did Luka score in his last 8 road games?") == [road, last]
    assert steps(
        "In Luka’s last 8 games this season, how many points did he score on the road?"
    ) == [
        last,
        road,
    ]
    assert steps(
        "Among his last 8 games with 20+ points, how many assists did Luka average on the road?"
    ) == [
        {"stat": "pts", "min_value": 20},
        last,
        road,
    ]
    cut = {"last": 5}
    scored = {"stat": "pts", "min_value": 25}
    assert steps("What was Jokic's assist average in his last 5 games with 25+ points?") == [
        scored,
        cut,
    ]
    assert steps(
        "In Jokic's last 5 games of 2025-26, how many assists did he average when he scored 25+ points?"
    ) == [cut, scored]


def test_window_modifiers_and_outer_predicates_are_separate_scopes():
    east = {"field": "conference", "value": "East", "side": "opponent"}
    last = {"last": 10}
    win = {"wl": "W"}
    road = {"venue": "away"}
    assert steps(
        "What was the Knicks' record in their last 10 games against Eastern Conference teams?"
    ) == [east, last]
    assert steps(
        "What was the Knicks' record against Eastern Conference teams in their last 10 games?"
    ) == [last, east]
    assert steps(
        "In Luka's last 10 wins against Eastern Conference teams, how many points did he score on the road?"
    ) == [win, east, last, road]
    assert steps(
        "How many points did Luka score on the road in his last 10 wins against Eastern Conference teams?"
    ) == [win, east, last, road]
    assert steps(
        "How many times did Luka score 30+ points in his last 10 qualifying games with 7+ assists?"
    ) == [
        {"stat": "ast", "min_value": 7},
        last,
        {"stat": "pts", "min_value": 30},
    ]


def test_named_opponents_use_ordered_filters_for_recent_games():
    boston = {"side": "opponent", "ids": (BOS,)}
    last = {"last": 10}
    q = ask("How many of the Knicks' last 10 games in 2025-26 were against the Celtics?")
    assert q.team_ids == (NYK,) and q.opponent_ids is None and q.calculation == "count"
    assert [s.model_dump(exclude_defaults=True) for s in q.steps] == [last, boston]
    assert steps("Knicks record in their last 10 games against the Celtics") == [boston, last]
    assert steps("Knicks record in their last 10 games excluding the Celtics") == [
        last,
        {"op": "not", "conditions": (boston,)},
    ]
    assert steps("Luka points in his last 10 games against Boston and New York") == [
        {"side": "opponent", "ids": (BOS, NYK)},
        last,
    ]


def test_player_presence_is_qualified_or_checked_within_the_requested_games():
    last = {"last": 10}
    presence = {"player_id": 2}
    assert steps("Denver record in their last 10 games with Jokic") == [presence, last]
    assert steps("Denver record within their last 10 games with Jokic") == [last, presence]
    assert steps("In Denver's last 10 games, what was their record with Jokic?") == [last, presence]


def test_record_as_a_verb_keeps_a_count_and_its_measured_statistic():
    q = ask(
        "In Jokic's last eight regular season games in 2025-26, how many times did he record 10+ assists in wins?"
    )
    assert q.subject == "player" and q.calculation == "count" and q.metric == "ast"
    assert q.steps[0].last == 8 and q.steps[1].stat == "ast" and q.steps[2].wl == "W"
    assert ask("Denver record in games when Jokic recorded 10+ assists").calculation == "record"


def test_one_named_extreme_stretch_does_not_limit_lists_or_leaderboards():
    q = ask(
        "What was the best 5-game stretch by three-point percentage for Luka in 2024-25, minimum 35 attempts?"
    )
    assert (q.width, q.metric, q.min_attempts, q.rank, q.limit) == (5, "fg3_pct", 35, "desc", 1)
    assert ask("Miami worst three-game scoring stretch").limit == 1
    assert ask("Jokic lowest PPG over a rolling 5-game window").limit == 1
    assert ask("Jokic highest PPG over rolling 5-game windows").limit is None
    assert ask("Luka best five-game scoring stretches").limit is None
    assert ask("Which teams had the best three-game stretch by total points?").limit is None
    assert ask("Who had the most assists in a 3-game span?").limit is None
    assert ask("Rank Luka by highest points over a rolling five-game window").limit is None
    assert ask("Luka top 3 five-game stretches by total assists").limit == 3


@pytest.mark.parametrize("name", ["Ari West’s", "West's", "the Knicks’", "New York Knicks'"])
def test_outer_filters_stay_outside_a_named_window(name):
    resolve = {"ari west": 7, "west": 7}.get

    def scoped(text):
        request = translate(f"{text} in 2025-26", resolver=resolve)
        return [s.model_dump(exclude_defaults=True) for s in request.steps]

    road_win = [{"venue": "away"}, {"wl": "W"}]
    window = {"last": 5}
    assert scoped(f"{name} last 5 road wins") == [*road_win, window]
    assert scoped(f"road wins in {name} last five games") == [window, *road_win]
    assert scoped(f"wins among {name} last 5 road games") == [road_win[0], window, road_win[1]]


def test_a_named_window_preserves_its_qualifiers_and_does_not_move_unrelated_filters():
    ast = {"stat": "ast", "min_value": 5}
    win = {"wl": "W"}
    assert steps("wins in Luka's last 5 games with 5+ assists") == [ast, {"last": 5}, win]
    opening = ask("PPG in wins in Luka's first 5 games with 5+ assists").stages[0]
    assert [s.model_dump(exclude_defaults=True) for s in opening.steps] == [ast]
    assert [s.model_dump(exclude_defaults=True) for s in opening.window.after] == [win]
    assert steps("Luka PPG in wins last 5 games") == [win, {"last": 5}]
    assert steps("Luka last 5 games with 5+ assists") == [ast, {"last": 5}]
