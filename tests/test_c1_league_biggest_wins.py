""" "Biggest wins in 2025-26" with no team ranks every team's games (2026-12-08).

The question was unrouted. Each game is listed once: the winner's row for
wins and blowouts, the loser's for losses. A clause the list cannot read
("by rookies", "with 20 threes") still leaves it unanswered rather than
dropped. Expected values are counted with pandas from the fixture.
"""

import pytest

from nbatools.data_source import data_read_csv
from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.fixture_data, pytest.mark.query]


def _games(season_type: str = "regular_season"):
    return data_read_csv(f"raw/team_game_stats/2025-26_{season_type}.csv")


def _finder(query: str) -> list[dict]:
    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason, result.metadata)
    assert result.route == "game_finder"
    assert not result.metadata.get("team")
    return result.result.to_dict()["sections"]["finder"]


def _keys(rows) -> list[tuple[str, int]]:
    return [(str(r["game_id"]).zfill(10), int(r["plus_minus"])) for r in rows]


def _top(frame, n, ascending=False) -> list[int]:
    return list(frame["plus_minus"].sort_values(ascending=ascending).astype(int).head(n))


def test_biggest_wins_rank_the_winners_by_margin():
    games = _games()
    wins = games[games["wl"] == "W"]
    rows = _finder("biggest wins in 2025-26")
    assert [m for _, m in _keys(rows)] == _top(wins, 25)
    # One row per game.
    assert len({g for g, _ in _keys(rows)}) == len(rows)


def test_biggest_win_is_one_game():
    wins = _games().query("wl == 'W'")
    rows = _finder("biggest win in 2025-26")
    assert [m for _, m in _keys(rows)] == _top(wins, 1)


def test_biggest_losses_rank_the_losers_by_margin():
    losses = _games().query("wl == 'L'")
    rows = _finder("biggest losses in 2025-26")
    assert all(r["wl"] == "L" for r in rows)
    assert [m for _, m in _keys(rows)] == _top(losses, 25, ascending=True)


def test_blowouts_keep_the_15_point_bar():
    wins = _games().query("wl == 'W' and plus_minus >= 15")
    rows = _finder("5 biggest blowouts in 2025-26")
    assert [m for _, m in _keys(rows)] == _top(wins, 5)
    rows = _finder("biggest blowouts in 2025-26")
    assert len(rows) == min(25, len(wins))
    assert all(r["plus_minus"] >= 15 for r in rows)


def test_road_and_opponent_filters_are_kept():
    games = _games()
    road = games.query("wl == 'W' and is_away")
    rows = _finder("biggest road wins in 2025-26")
    assert [m for _, m in _keys(rows)] == _top(road, 25)

    beat_lakers = games.query("wl == 'W' and opponent_team_abbr == 'LAL'")
    rows = _finder("biggest wins against the lakers in 2025-26")
    assert all(r["opponent_team_abbr"] == "LAL" for r in rows)
    assert [m for _, m in _keys(rows)] == _top(beat_lakers, 25)


def test_playoff_wins():
    wins = _games("playoffs").query("wl == 'W'")
    rows = _finder("biggest playoff wins in 2025-26")
    assert [m for _, m in _keys(rows)] == _top(wins, 25)


@pytest.mark.parametrize(
    "query",
    [
        "biggest wins by rookies in 2025-26",
        "biggest wins in 2025-26 with 20 threes",
    ],
)
def test_unread_clauses_are_not_dropped(query):
    result = execute_natural_query(query)
    assert result.result_status != "ok"


def test_a_named_team_is_unchanged():
    result = execute_natural_query("lakers biggest wins in 2025-26")
    assert result.result_status == "ok"
    assert result.metadata.get("team") == "LAL"


@pytest.mark.parametrize(
    "query,n", [("biggest wins", 25), ("biggest win", 1), ("top 5 wins", 5), ("best wins", 25)]
)
def test_no_season_named_is_this_season(query, n):
    # The fixture's current season is 2025-26.
    wins = _games().query("wl == 'W'")
    rows = _finder(query)
    assert [m for _, m in _keys(rows)] == _top(wins, n)


def test_no_season_named_losses_and_road():
    games = _games()
    assert [m for _, m in _keys(_finder("biggest losses"))] == _top(
        games.query("wl == 'L'"), 25, ascending=True
    )
    assert [m for _, m in _keys(_finder("biggest road wins"))] == _top(
        games.query("wl == 'W' and is_away"), 25
    )


@pytest.mark.parametrize(
    "query",
    [
        "biggest wins of all time",
        "biggest wins ever",
        "biggest wins in nba history",
        "biggest wins in league history",
        "biggest wins in the history of the nba",
    ],
)
def test_all_time_words_search_every_season(query):
    import pandas as pd

    wins = pd.concat(
        [
            data_read_csv(f"raw/team_game_stats/{season}_regular_season.csv")
            for season in ("2023-24", "2024-25", "2025-26")
        ]
    ).query("wl == 'W'")
    result = execute_natural_query(query)
    assert result.metadata["start_season"] == "1996-97"
    rows = _finder(query)
    assert [m for _, m in _keys(rows)] == _top(wins, 25)


def test_a_count_before_the_phrase_is_read():
    wins = _games().query("wl == 'W'")
    rows = _finder("show me the 10 biggest wins in 2025-26")
    assert [m for _, m in _keys(rows)] == _top(wins, 10)


@pytest.mark.parametrize(
    "query",
    [
        "biggest wins in 2025-26 game 82",
        "biggest wins in 2025-26 at 20",
        "biggest wins in 2025-26 the 5",
    ],
)
def test_unread_numbers_and_years_are_not_dropped(query):
    assert execute_natural_query(query).result_status != "ok"


@pytest.mark.parametrize(
    "query,scope",
    [
        ("biggest wins ever since 2024", (None, "2024-25", "2025-26")),
        ("biggest wins since 2024 in nba history", (None, "2024-25", "2025-26")),
        ("biggest wins in 2025-26 ever", ("2025-26", None, None)),
        ("biggest wins in the last 3 seasons", (None, "2023-24", "2025-26")),
        ("biggest wins in the past 2 seasons", (None, "2024-25", "2025-26")),
        # "last year" and "N years ago" name one season, counted back from 2025-26.
        ("biggest wins last year", ("2024-25", None, None)),
        ("biggest wins 2 years ago", ("2023-24", None, None)),
    ],
)
def test_a_named_scope_stands_beside_all_time_words(query, scope):
    result = execute_natural_query(query)
    assert result.result_status == "ok", result.metadata
    metadata = result.metadata
    assert (metadata["season"], metadata["start_season"], metadata["end_season"]) == scope


@pytest.mark.parametrize(
    "query", ["biggest wins of all time in 2025-26", "game 82 biggest wins in 2025-26"]
)
def test_contradictions_and_game_numbers_are_not_answered(query):
    assert execute_natural_query(query).result_status != "ok"


@pytest.mark.parametrize(
    "query",
    [
        "biggest blowouts in league history",
        "biggest wins against the lakers in league history",
        "biggest wins by 30 or more in league history",
    ],
)
def test_history_words_widen_when_the_season_was_only_defaulted(query):
    # An opponent or a margin bar makes the parser default a season; that is
    # not a season the question named.
    result = execute_natural_query(query)
    assert result.result_status == "ok", result.metadata
    assert (result.metadata["start_season"], result.metadata["end_season"]) == (
        "1996-97",
        "2025-26",
    )
