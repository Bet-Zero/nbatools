"""Meaning checks, deliberately independent of data, arithmetic and transport."""

from datetime import date

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.engine import PlayerGameRequest
from nbatools.interpretation import Clarification, Unsupported, interpret, translate

NAMES = {"luka doncic": 1, "luka": 1, "nikola jokic": 2, "joker": 2, "jokic": 2, "sga": 3}


def identify(name):
    if name == "green":
        raise Clarification("Which Green?")
    return NAMES.get(name)


def ask(query):
    return translate(query, resolver=identify)


def test_first_leaderboard_and_single_condition_changes():
    board = dict(
        season="2025-26",
        season_type="Regular Season",
        steps=[{"wl": "W"}, {"stat": "ast", "min_value": 5}],
        metric="pts",
        calculation="average",
        minimum=10,
        rank="desc",
    )
    question = "Who averaged the most points in wins with at least five assists in 2025–26, minimum 10 such games?"
    assert ask(question) == PlayerGameRequest(**board)
    assert ask(question.replace("points", "assists")) == PlayerGameRequest(
        **(board | {"metric": "ast"})
    )
    board["steps"][1]["min_value"] = 6
    assert ask(question.replace("five", "six")) == PlayerGameRequest(**board)
    board["steps"][1].update(min_value=5, max_value=5)
    assert ask(question.replace("at least", "exactly")) == PlayerGameRequest(**board)


@pytest.mark.parametrize(
    "words",
    [
        "2025-26 regular season PPG leaders in wins with 5+ assists (min. 10 games)",
        "Rank players by points per game in wins with >=5 AST, minimum of 10 games, 2025/26",
        "Highest scoring average in wins with 5 or more assists for 2026, 10+ games",
        "Who had the highest PPG in wins when they had at least 5 assists, at least ten such games in 2025-2026?",
    ],
)
def test_metric_is_distinct_from_condition_and_minimum(words):
    result = ask(words)
    assert (result.season, result.metric, result.rank, result.minimum, result.calculation) == (
        "2025-26",
        "pts",
        "desc",
        10,
        "average",
    )
    assert [s.model_dump(exclude_none=True, exclude_defaults=True) for s in result.steps] == [
        {"wl": "W"},
        {"stat": "ast", "min_value": 5},
    ]


def test_recombination_and_direction():
    assert ask(
        "Bottom 7 players by total rebounds in losses with over 18 points and no assists, min 3 games, 2024 playoffs"
    ) == PlayerGameRequest(
        season="2023-24",
        season_type="Playoffs",
        steps=[
            {"wl": "L"},
            {"stat": "pts", "min_value": 18, "strict_min": True},
            {"stat": "ast", "min_value": 0, "max_value": 0},
        ],
        metric="reb",
        calculation="total",
        rank="asc",
        include_ties=True,
        limit=7,
        minimum=3,
    )
    assert ask("Who had the most games with 30+ points in 2025/26?").calculation == "count"
    assert ask("Who had the most total points in wins with 5+ assists?").calculation == "total"


def test_last_qualifiers_and_last_appearances_are_different():
    base = "How many times did Nikola Jokić score 30+ points"
    assert [
        s.model_dump(exclude_none=True, exclude_defaults=True)
        for s in ask(base + " in his last ten games in 2024?").steps
    ] == [{"last": 10}, {"stat": "pts", "min_value": 30}]
    listed = ask("Show the Joker's last 10 games with over 30 points in 2023–24")
    assert [s.model_dump(exclude_none=True, exclude_defaults=True) for s in listed.steps] == [
        {"stat": "pts", "min_value": 30, "strict_min": True},
        {"last": 10},
    ]
    assert listed.calculation == "games" and listed.player_ids == (2,)


def test_names_and_split():
    result = ask(
        "Compare SGA and Luka Dončić by RPG, split by venue, in the 2025-26 regular season"
    )
    assert (result.player_ids, result.group_by, result.rank, result.metric) == (
        (3, 1),
        "player_venue",
        None,
        "reb",
    )
    assert ask("Jokic points per game, home vs away, 2024").group_by == "player_venue"


def test_time_comes_from_one_pinned_day():
    with request_calendar(date(2026, 12, 12)):
        request, notes = interpret("Luka PPG", resolver=identify)
        assert request.season == "2026-27" and any("2026-27" in note for note in notes)
        assert ask("Luka total points last season").season == "2025-26"
        assert ask("Luka points this season").season == "2026-27"
        assert ask("Luka points in 2024").season == "2023-24"


@pytest.mark.parametrize(
    "query",
    [
        "Green assists in 2025-26",
        "How many games did Luka have with 20 points and 10 assists in 2024 or 2026?",
        "Luka wins and losses PPG",
        "Who led in points and rebounds in 2026?",
        "Who ranked by lowest and highest assists in wins?",
        "Rank players by assists, min 5 games, min 20 games",
    ],
)
def test_ambiguity(query):
    with pytest.raises(Clarification):
        ask(query)


@pytest.mark.parametrize(
    "clause",
    [
        "except Mondays",
        "before kickoff",
        "while injured",
        "by quarter",
        "not in wins",
        "when the score was tied",
    ],
)
def test_unknown_condition_does_not_weaken_answer(clause):
    with pytest.raises((Unsupported, Clarification)):
        ask("Luka total points in games with 5+ assists " + clause)


@pytest.mark.parametrize(
    "clause",
    [
        "at least 5 assists",
        "assists >= 5",
        "five assists or more",
        "five or more assists",
    ],
)
def test_equivalent_comparison_order(clause):
    q = ask(f"Highest PPG in wins with {clause}, min 10 games in 2024")
    assert (q.metric, q.calculation, q.steps[-1].stat, q.steps[-1].min_value) == (
        "pts",
        "average",
        "ast",
        5,
    )


@pytest.mark.parametrize(
    "query",
    [
        "Luka PPG while averaging 10+ assists",
        "Who led the league in average rebounds when Luka had 5+ APG?",
        "Joker and SGA combined points this season",
        "Who scored 5+ assists in wins?",
        "Which players with 2000 points in 2024 averaged 5 rebounds?",
        "Who had at least 2000 points in 2024?",
    ],
)
def test_do_not_confuse_grains_or_unrelated_metrics(query):
    with pytest.raises((Unsupported, Clarification)):
        ask(query)


def test_names_that_can_refer_to_multiple_people(monkeypatch):
    from nbatools.data.identity import entity_resolution as entities
    from nbatools.interpretation.language import player_id

    monkeypatch.setattr(
        entities,
        "resolve_player",
        lambda phrase: entities.ResolutionResult(
            resolved="Player Green",
            candidates=["Player Green"],
            confidence="confident",
            source="alias",
        ),
    )
    monkeypatch.setattr(
        entities, "player_last_name_candidates", lambda phrase: ["Player Green", "Another Green"]
    )
    monkeypatch.setattr(
        entities,
        "player_ids_for_name",
        lambda name: frozenset({"1"}) if name == "Player Green" else frozenset({"2"}),
    )
    monkeypatch.setattr(
        entities, "player_seasons_for_name", lambda name, available: frozenset(available)
    )
    with pytest.raises(Clarification, match="Another Green"):
        player_id("green", season="2024-25")


def test_time_and_slots_survive_scope_changes():
    result = ask(
        "Which players had the fewest APG in losses when scoring twenty-five or more points, at least 10 games?"
    )
    assert result.rank == "asc" and result.metric == "ast"
    assert result.steps[1].stat == "pts" and result.steps[1].min_value == 25
    assert ask("How many games did SGA play in the 2025–26 season?").calculation == "count"


@pytest.mark.parametrize(
    "query",
    [
        "How many times did Nikola Jokić have at least ten points and rebounds in 2024–25?",
        "How many games did Nikola Jokić have rebounds and ten points?",
        "Who averaged the most assists in games with 10+ rebounds per game in 2024–25?",
    ],
)
def test_metric_owner_and_grain_cannot_be_dropped(query):
    with pytest.raises((Clarification, Unsupported)):
        ask(query)


def test_average_qualification_and_game_condition_are_different():
    leaders = ask("Who led the league in average rebounds with 5+ APG?")
    assert not leaders.steps and leaders.analysis.rank_by == "avg_reb"
    (floor,) = leaders.analysis.having
    assert (floor.column, floor.op, floor.value) == ("avg_ast", "ge", 5)
    ranked = ask("Who averaged the most assists with 10+ rebounds per game in 2024–25?")
    assert not ranked.steps and ranked.analysis.rank_by == "avg_ast"
    (test,) = ranked.analysis.having
    assert (test.column, test.op, test.value) == ("avg_reb", "ge", 10)
    filtered = ask("Who averaged the most assists in games with 10+ rebounds in 2024–25?")
    assert filtered.metric == "ast" and filtered.calculation == "average"
    assert filtered.steps[0].stat == "reb" and filtered.steps[0].min_value == 10


@pytest.mark.parametrize("adjective", ["qualifying", "matching", "such"])
def test_window_filters_first_for_matching_appearances(adjective):
    req = ask(
        f"How many rebounds did Nikola Jokić have in his last 10 {adjective} games with 5+ assists in 2024–25?"
    )
    assert req.metric == "reb" and req.calculation == "total"
    assert req.steps[0].stat == "ast" and req.steps[1].last == 10


@pytest.mark.parametrize(
    "phrase",
    [
        "points per game did Luka score",
        "points did Luka average",
        "points did Luka score on average",
    ],
)
def test_question_words_do_not_override_explicit_unit(phrase):
    assert ask(f"How many {phrase} in 2024?").calculation == "average"


def test_highest_scoring_game_and_highest_average_are_distinct():
    game = ask("What is Nikola Jokic’s highest scoring game in 2024–25?")
    assert (game.group_by, game.rank, game.calculation, game.metric, game.limit) == (
        ("player", "game"),
        "desc",
        "total",
        "pts",
        1,
    )
    assert ask("Joker's top 5 scoring games in 2024").limit == 5
    high = ask("Who scored the most points in a game?")
    assert high.group_by == "player" and high.calculation == "high"
    assert ask("Who averaged the most points per game?").calculation == "average"


def test_zero_and_strict_conditions():
    query = ask("How many games did Luka have with no turnovers and more than 4 assists?")
    assert (
        query.steps[0].stat == "tov" and query.steps[0].min_value == query.steps[0].max_value == 0
    )
    assert (
        query.steps[1].stat == "ast" and query.steps[1].min_value == 4 and query.steps[1].strict_min
    )


@pytest.mark.parametrize(
    ("phrase", "metric"),
    [
        ("field goal percentage", "fg_pct"),
        ("FG%", "fg_pct"),
        ("3P%", "fg3_pct"),
        ("three-point percentage", "fg3_pct"),
        ("free throw percentage", "ft_pct"),
        ("true shooting", "ts_pct"),
        ("effective FG%", "efg_pct"),
    ],
)
def test_rate_and_attempt_qualifiers(phrase, metric):
    q = ask(f"Luka {phrase} in wins with 5+ assists in 2025–26")
    assert q.metric == metric and q.calculation == "rate"
    assert q.steps[1].stat == "ast"
    assert ask("Highest FG% in wins, minimum 200 FGA").min_attempts == 200
    with pytest.raises(Unsupported):
        ask("Highest 3P% with at least 10 FTA")


@pytest.mark.parametrize(
    ("phrase", "metric"),
    [
        ("offensive rebounds", "oreb"),
        ("defensive rebounds", "dreb"),
        ("steals", "stl"),
        ("blocks", "blk"),
        ("fouls", "pf"),
        ("minutes", "minutes"),
        ("plus/minus", "plus_minus"),
        ("game score", "game_score"),
        ("made threes", "fg3m"),
        ("three point attempts", "fg3a"),
        ("free throws made", "ftm"),
        ("turnovers", "tov"),
    ],
)
def test_box_measures(phrase, metric):
    q = ask(f"Who had the most total {phrase} in wins with over 5.5 assists?")
    assert q.metric == metric and q.calculation == "total"
    assert q.steps[-1].min_value == 5.5 and q.steps[-1].strict_min


def test_attempt_filter_is_distinct_from_group_attempt_floor():
    q = ask(
        "SGA eFG% in his last six qualifying games with 7+ threes attempted, minimum 50 FGA in 2024-25"
    )
    assert q.metric == "efg_pct" and q.min_attempts == 50
    assert q.steps[0].stat == "fg3a" and q.steps[0].min_value == 7 and q.steps[1].last == 6
    q = ask("Luka total assists with 10+ free throws attempted")
    assert q.min_attempts is None and q.steps[0].stat == "fta"


def test_shared_minimum_binds_game_and_attempt_units_in_either_order():
    board = "Highest 3P% as starters in road wins with at least 3 assists in 2025-26, "
    explicit = ask(board + "minimum 6 such games and minimum 17 attempts")
    assert explicit.minimum == 6 and explicit.min_attempts == 17
    assert ask(board + "minimum 6 such games and 17 attempts") == explicit
    assert ask(board + "at least 17 three point attempts and six appearances") == explicit
    with pytest.raises(Unsupported):
        ask(board + "minimum 6 qualifying games and 17 FTA")
    with pytest.raises((Unsupported, Clarification)):
        ask(board + "minimum 6 games or 17 attempts")
    thresholds = ask("Luka total points with at least 5 FTA and 9 FGA")
    assert thresholds.min_attempts is None
    assert [step.stat for step in thresholds.steps] == ["fta", "fga"]


def test_single_subject_extreme_uses_the_game_grain():
    q = ask("Luka highest Game Score this season")
    assert q.group_by == ("player", "game") and q.metric == "game_score"
    assert q.calculation == "total" and q.limit == 1
    q = ask("Luka season high points in 2025-26")
    assert q.group_by == ("player", "game") and q.metric == "pts" and q.limit == 1
    assert ask("Luka highest average Game Score by month").group_by == ("player", "month")


def test_ambiguous_name_never_offers_a_truncated_league_list(monkeypatch):
    from types import SimpleNamespace

    from nbatools.interpretation.language import entity_resolution, player_id

    names = ["A Green", "B Green", "C Green", "D Green"]
    monkeypatch.setattr(
        entity_resolution, "resolve_player", lambda _: SimpleNamespace(candidates=names)
    )
    monkeypatch.setattr(entity_resolution, "player_last_name_candidates", lambda _: names)
    with pytest.raises(Clarification, match="full name") as large:
        player_id("green")
    assert all(name not in str(large.value) for name in names)
    names.pop()
    with pytest.raises(Clarification) as small:
        player_id("green")
    assert all(name in str(small.value) for name in names)


@pytest.mark.parametrize(
    ("phrase", "steps"),
    [
        ("at home", [{"venue": "home"}]),
        ("in losses", [{"wl": "L"}]),
        ("on the road", [{"venue": "away"}]),
        ("in the last 10 games", [{"last": 10}]),
        ("without Nikola Jokic", [{"player_id": 2, "state": "without"}]),
    ],
)
def test_stat_continuations_preserve_scope_and_units(phrase, steps):
    assert ask(f"Luka Doncic APG in 2025-26 {phrase}") == PlayerGameRequest(
        season="2025-26",
        season_type="Regular Season",
        player_ids=[1],
        steps=steps,
        metric="ast",
        calculation="average",
    )
