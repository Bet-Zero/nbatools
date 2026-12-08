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
