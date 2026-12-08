"""Player per-game "in a season" boards rank full seasons (2026-12-08).

"highest points per game in a season since 1997" ranked Luka Doncic 20
games into 2026-27 above James Harden's 2018-19. Team boards already keep
only seasons with at least half the most games; player per-game boards now
do the same. Totals and playoffs keep every season.
"""

import pytest

from nbatools.commands import season_leaders

pytestmark = pytest.mark.query


def _flag(monkeypatch, **kwargs) -> bool:
    seen = {}

    def capture(build, call_kwargs, *, target_col, name_col, full_seasons_only=False):
        seen["full"] = full_seasons_only
        return None

    monkeypatch.setattr(season_leaders, "best_single_seasons", capture)
    season_leaders.build_result(
        per_season=True, start_season="1996-97", end_season="2025-26", **kwargs
    )
    return seen["full"]


@pytest.mark.parametrize("stat", ["pts", "ast", "fg_pct", "win_pct"])
def test_per_game_boards_rank_full_seasons(monkeypatch, stat):
    assert _flag(monkeypatch, stat=stat) is True


@pytest.mark.parametrize("stat", ["pts_total", "games_played"])
def test_total_boards_keep_every_season(monkeypatch, stat):
    assert _flag(monkeypatch, stat=stat) is False


def test_playoff_boards_keep_every_season(monkeypatch):
    assert _flag(monkeypatch, stat="pts", season_type="Playoffs") is False


def test_a_total_threshold_list_keeps_every_season(monkeypatch):
    assert _flag(monkeypatch, stat="fg3m", min_total=300) is False


@pytest.mark.parametrize("query", ["who won the 2016 title", "most titles since 2000"])
def test_title_answers_are_playoff_answers(query):
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query(query)
    assert parsed["route"] == "playoff_appearances"
    assert parsed["season_type"] == "Playoffs"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"stat": "games_40p"},
        {"stat": "pts", "min_games": 10},
        {"stat": "pts", "start_date": "2024-01-01"},
    ],
)
def test_counts_a_stated_minimum_and_dates_keep_every_season(monkeypatch, kwargs):
    assert _flag(monkeypatch, **kwargs) is False


def test_the_floor_sees_every_row_before_the_limit():
    """A full season ranked below short ones in its own season can lead the span."""
    import pandas as pd

    from nbatools.commands._single_season_boards import best_single_seasons
    from nbatools.commands.structured_results import LeaderboardResult

    seasons = {
        "2023-24": [
            ("Short A", 10, 0.9),
            ("Short B", 12, 1.0),
            ("Short C", 11, 1.1),
            ("Full", 70, 1.5),
        ],
        "2024-25": [("D", 82, 2.5), ("E", 80, 2.6), ("F", 78, 2.7), ("G", 76, 2.8)],
    }

    def build(*, season, limit, ascending, **_):
        rows = sorted(seasons[season], key=lambda r: r[2], reverse=not ascending)[:limit]
        frame = pd.DataFrame(rows, columns=["player_name", "games_played", "pts_per_game"])
        frame.insert(0, "rank", range(1, len(frame) + 1))
        frame["season"] = season
        return LeaderboardResult(leaders=frame, current_through=None)

    result = best_single_seasons(
        build,
        {
            "start_season": "2023-24",
            "end_season": "2024-25",
            "season_type": "Regular Season",
            "limit": 3,
            "ascending": True,
        },
        target_col="pts_per_game",
        name_col="player_name",
        full_seasons_only=True,
    )
    assert list(result.leaders["player_name"]) == ["Full", "D", "E"]
