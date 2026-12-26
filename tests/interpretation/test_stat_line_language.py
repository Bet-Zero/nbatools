"""Only declared stat-line syntax crosses the interpretation boundary."""

import pytest

from nbatools.engine import AnalysisRequest
from nbatools.interpretation import Clarification, Unsupported, interpret


def ask(text):
    def no_directory(name):
        pytest.fail("This question does not need identity data")

    request, _ = interpret(text, resolver=no_directory)
    assert isinstance(request, AnalysisRequest)
    return request


def test_keeps_averages_separate_from_row_tests():
    q = ask(
        "Which players averaged at least 12 points and 5 assists in 2024-25 road losses, minimum 3 games, ranked by assists in games with (8+ rebounds or 10+ assists)?"
    )
    assert q.season == "2024-25" and q.analysis.rank_by == "avg_ast"
    assert [(t.column, t.op, t.value) for t in q.analysis.having] == [
        ("avg_pts", "ge", 12),
        ("avg_ast", "ge", 5),
    ]
    assert q.steps[0].venue == "away" and q.steps[1].wl == "L" and q.steps[2].op == "or"
    assert [x.stat for x in q.steps[2].conditions] == ["reb", "ast"]
    assert q.analysis.minimums[0].minimum == 3


def test_explicit_peer_group_and_attempt_type():
    q = ask(
        "Top 3 players per team by average assists in 2023–24 road wins, minimum 20 games per team, minimum 70 field goal attempts. Include total rebounds and FG%."
    )
    assert q.analysis.measures == ("avg_ast", "total_reb", "fg_pct")
    assert q.groups == ("player", "team") and q.analysis.within == ("team",)
    assert q.analysis.top == 3 and q.limit is None
    assert [(f.stat, f.minimum, f.by) for f in q.analysis.minimums] == [
        ("games", 20, q.groups),
        ("fga", 70, q.groups),
    ]


def test_team_and_season_scope():
    q = ask(
        "Rank teams by average rebounds and total steals within each season from 2022-23 through 2024-25. Include turnovers."
    )
    assert q.groups == ("team", "season") and q.analysis.within == ("season",)
    assert q.analysis.measures == ("avg_reb", "total_stl", "avg_tov")
    assert (q.season, q.end_season) == ("2022-23", "2024-25")


@pytest.mark.parametrize(
    "text",
    [
        "Which players averaged at least 25 points or 7 rebounds?",
        "Which players averaged at least 25 points and 7 rebounds against elite defenses?",
        "Which players averaged at least 25 points and 7 rebounds on exactly 5 attempts?",
        "Top 2 players per team by average assists and turnovers excluding rookies",
        "Rank teams by average assists and turnovers in games with 6+ rebounds and a special qualifier",
        "Which players averaged at least 25 points and 7 assists? Rank by steals and rank by assists",
        "Rank players by average points and total points. Rank by points.",
    ],
)
def test_never_drop_unknown_or_ambiguous_meaning(text):
    with pytest.raises((Clarification, Unsupported)):
        ask(text)


@pytest.mark.parametrize(
    "phrase,column,direction",
    [
        ("ranked by lowest turnovers", "avg_tov", "asc"),
        ("with the highest total rebounds", "total_reb", "desc"),
        ("rank by assists per game", "avg_ast", "desc"),
        ("rank by total assists ascending", "total_ast", "asc"),
    ],
)
def test_ranking_words_apply_to_the_named_column(phrase, column, direction):
    q = ask("Which players averaged at least 25 points and 7 assists in 2024-25? " + phrase)
    assert q.rank == direction and q.analysis.rank_by == column
    assert q.analysis.measures[0] == "avg_pts" and column in q.analysis.measures


def test_scoring_board_on_each_team_with_per_game_and_season_attempts():
    q = ask("Top 3 players on each team by points per game in 2024-25")
    assert q.analysis.within == ("team",) and q.analysis.rank_by == "avg_pts"
    q = ask(
        "Which players averaged at least 6 three-point attempts and 2 assists in 2024-25? "
        "Minimum 150 three-point attempts, include FG%."
    )
    assert [(m.stat, m.minimum) for m in q.analysis.minimums] == [("fg3a", 150)]
    explicit = ask(
        "Which players averaged at least 6 three-point attempts per game and 2 assists in 2024-25? "
        "Minimum 150 three-point attempts, include FG%."
    )
    assert q == explicit
    assert [(h.column, h.value) for h in q.analysis.having] == [("avg_fg3a", 6), ("avg_ast", 2)]


@pytest.mark.parametrize(
    "phrase",
    [
        "with 7+ rebounds",
        "with at least 4 steals",
        "ranked by highest assists and lowest turnovers",
        "with highest assists and highest turnovers",
        "ranked by",
        "ranked by average points per game and ranked by assists",
    ],
)
def test_ambiguous_scopes_and_multiple_directions_require_clarification(phrase):
    with pytest.raises((Clarification, Unsupported)):
        ask("Which players averaged at least 20 points and 5 assists in 2024-25 " + phrase)


def test_a_displayed_record_does_not_select_wins_or_losses():
    q = ask(
        "Rank teams by win percentage and average rebounds in 2024-25 road games, "
        "minimum 20 games. Include wins and losses."
    )
    assert q.analysis.measures == ("win_pct", "avg_reb", "wins", "losses")
    assert q.analysis.rank_by == "win_pct" and q.subject == "team"
    assert len(q.steps) == 1 and q.steps[0].venue == "away"
    q = ask("Top 3 players per team by average points in wins in 2023-24. Include assists.")
    assert q.analysis.measures == ("avg_pts", "avg_ast")
    assert len(q.steps) == 1 and q.steps[0].wl == "W"


@pytest.mark.parametrize(
    ("question", "column", "direction", "n", "stat", "minimum"),
    [
        ("Top 10 FG%, minimum 20 games in 2024–25", "fg_pct", "desc", 10, "games", 20),
        ("Top 5 by true shooting in 2023–24, minimum 500 FGA", "ts_pct", "desc", 5, "fga", 500),
        (
            "Bottom 4 players by 3P% in 2007–08, minimum 150 three point attempts",
            "fg3_pct",
            "asc",
            4,
            "fg3a",
            150,
        ),
    ],
)
def test_qualified_rate_boards_are_analytical_rank_cutoffs(
    question, column, direction, n, stat, minimum
):
    request = ask(question)
    assert request.rank == direction and request.limit is None
    assert request.analysis.measures == (column,)
    assert request.analysis.rank_by == column and request.analysis.top == n
    assert not request.steps
    assert [(m.stat, m.by, m.minimum) for m in request.analysis.minimums] == [
        (stat, ("player",), minimum)
    ]


def test_single_column_rate_cue_preserves_specialized_legacy_scopes():
    def read(condition):
        q, _ = interpret(
            f"Top 10 FG% {condition} in 2023-24, minimum 10 games", resolver=lambda _: ()
        )
        assert q.metric == "fg_pct" and q.rank == "desc" and q.minimum == 10 and q.limit == 10
        return q

    assert read("against Denver").opponent_ids == (1610612743,)
    assert read("in the last 25 games").steps[0].last == 25
    assert read("in the first quarter").period == "Q1"
    condition = read("with at least 2 assists").steps[0]
    assert condition.stat == "ast" and condition.min_value == 2


@pytest.mark.parametrize(
    "stat,metric,calc", [("FG%", "fg_pct", "rate"), ("assists per game", "ast", "average")]
)
@pytest.mark.parametrize(
    "phrase,last,minimum",
    [
        ("last 20 games minimum 10 games", 20, 10),
        ("minimum 6 games in the last 13 games", 13, 6),
        ("over the last 15 appearances min 4 appearances", 15, 4),
        ("last 8 games 3 games minimum", 8, 3),
        ("last 12 games minimum of 7 games", 12, 7),
    ],
)
def test_qualification_cannot_steal_a_recent_window(stat, metric, calc, phrase, last, minimum):
    from nbatools.engine import PlayerGameRequest

    actual, _ = interpret(f"top 10 {stat} {phrase} in 2023-24", resolver=lambda _: ())
    expected = PlayerGameRequest(
        season="2023-24",
        season_type="Regular Season",
        metric=metric,
        calculation=calc,
        rank="desc",
        include_ties=True,
        limit=10,
        steps=[dict(last=last)],
        minimum=minimum,
    )
    assert actual == expected


@pytest.mark.parametrize(
    "column,words",
    [("avg_pts", "points per game"), ("avg_reb", "rpg"), ("total_ast", "total assists")],
)
def test_explicit_qualified_board_uses_analytical_cutoff(column, words):
    q = ask(f"Top 8 {words} in 2023-24 minimum 15 games")
    assert q.limit is None and q.analysis.top == 8 and q.analysis.rank_by == column
    assert q.analysis.minimums[0].minimum == 15


def test_attempt_rate_alias_and_floor():
    q = ask("Top 6 players by free throw attempt rate minimum 100 fga in 2023-24")
    assert q.analysis.rank_by == "fta_rate" and q.analysis.minimums[0].stat == "fga"


@pytest.mark.parametrize("number", ["1.5", "150%"])
def test_unbounded_free_throw_rate_is_a_ratio_unless_explicit_percent(number):
    q = ask(
        f"Stat lines with free throw attempt rate >= {number} and 3+ rebounds per game in 2023-24"
    )
    assert q.analysis.having[0].value == 1.5


def test_recent_attempt_rate_and_qualified_team_appearances():
    q, _ = interpret("Top 6 FTA rate last 30 games in 2023-24", resolver=lambda _: ())
    assert q.metric == "fta_rate" and q.steps[0].last == 30 and q.limit == 6
    for words in [
        "FTA rate last 30 games minimum 10 games per team",
        "free throw attempt rate minimum 10 games per team over the last 30 games",
    ]:
        line = ask("Top 6 " + words + " in 2023-24")
        assert line.analysis.rank_by == "fta_rate" and line.analysis.top == 6
        assert line.steps[0].last == 30
        (rule,) = line.analysis.minimums
        assert rule.by == ("player", "team") and rule.minimum == 10


def test_both_sides_of_a_move_have_the_requested_team_floor():
    q, _ = interpret(
        "Compare rebounds per game in the last 17 appearances before each team change "
        "with the first 12 after in 2023-24 minimum 10 games per team",
        resolver=lambda _: (),
    )
    assert [s.window.size for s in q.stages[:2]] == [17, 12]
    for stage in q.stages[:2]:
        (rule,) = stage.minimums
        assert rule.by == ("player", "team") and rule.minimum == 10


@pytest.mark.parametrize(
    "phrase,venue",
    [
        ("50 or more regular-season road games", "away"),
        ("at least 50 away appearances", "away"),
        ("minimum 50 home games", "home"),
        ("50+ road games", "away"),
    ],
)
def test_floor_in_venue_phrase(phrase, venue):
    q = ask(
        f"Which players averaged at least 25 points, 7 rebounds and 7 assists in {phrase} "
        "in 2024–25? Include shooting percentages and turnovers. Rank by APG."
    )
    assert len(q.steps) == 1 and q.steps[0].venue == venue
    (floor,) = q.analysis.minimums
    assert (floor.minimum, floor.stat, floor.by) == (50, "games", ("player",))
    assert q.analysis.rank_by == "avg_ast" and q.rank == "desc"
    assert [(t.column, t.op, t.value) for t in q.analysis.having] == [
        ("avg_pts", "ge", 25),
        ("avg_reb", "ge", 7),
        ("avg_ast", "ge", 7),
    ]
