"""A player's game list with a stat bar and no season, on real data.

Companion to ``test_c1_no_season_game_lists.py`` (fixture). Expected games
are public record: Kobe Bryant's 81 (2006-01-22), Devin Booker's 70
(2017-03-24) and Joel Embiid's 70 (2024-01-22) are each the player's only
regular-season game at that mark.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    ("query", "date", "points"),
    [
        ("Kobe Bryant games with 80+ points", "2006-01-22", 81),
        ("Devin Booker games scoring 70 or more", "2017-03-24", 70),
        ("Joel Embiid games with 70 points", "2024-01-22", 70),
    ],
)
def test_no_season_named_finds_the_career_game(query, date, points):
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(query)
    assert result.result_status == "ok", result.metadata
    rows = result.result.to_dict()["sections"]["finder"]
    assert [(str(row["game_date"])[:10], int(row["pts"])) for row in rows] == [(date, points)]
    assert result.metadata["start_season"] == "1996-97"


def test_no_season_vs_an_opponent_searches_every_season():
    # Dirk Nowitzki (retired 2019) has no game this season, so every season
    # is searched. "stats vs the Celtics" reads as his averages against them;
    # expected games and points are read from the raw player rows.
    from nbatools.commands._seasons import int_to_season, resolve_career, season_to_int
    from nbatools.data_source import data_read_csv
    from nbatools.query_service import execute_natural_query

    start, end = resolve_career("Regular Season")
    points: list[float] = []
    for year in range(season_to_int(start), season_to_int(end) + 1):
        try:
            frame = data_read_csv(f"raw/player_game_stats/{int_to_season(year)}_regular_season.csv")
        except FileNotFoundError:
            continue
        rows = frame[
            (frame["player_name"] == "Dirk Nowitzki") & (frame["opponent_team_abbr"] == "BOS")
        ]
        points.extend(float(value) for value in rows["pts"])
    assert len(points) > 30  # he played Boston every season from 1998-99 to 2018-19

    result = execute_natural_query("dirk nowitzki stats vs the celtics")
    assert result.result_status == "ok", result.metadata
    assert result.route == "player_game_summary"
    (summary,) = result.result.to_dict()["sections"]["summary"]
    assert summary["games"] == len(points)
    assert summary["pts_avg"] == pytest.approx(sum(points) / len(points), abs=0.051)
    assert result.metadata["start_season"] == "1996-97"


def test_what_did_he_average_reads_the_player():
    # Public record: LeBron James averaged 25.3 points in 67 games in 2019-20.
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query("what did lebron average in 2019-20")
    assert result.result_status == "ok", result.metadata
    (summary,) = result.result.to_dict()["sections"]["summary"]
    assert summary["games"] == 67
    assert round(summary["pts_avg"], 1) == 25.3
