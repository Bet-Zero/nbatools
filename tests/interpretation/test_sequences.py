import pytest

from nbatools.data.identity.alignment import MIA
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
    assert q.steps[1].last == 5 and q.steps[2].stat == "fg3a"
    with pytest.raises(Clarification):
        ask("Luka PPG in his last 5 games and his last 10 wins")
