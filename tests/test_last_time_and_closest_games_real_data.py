""" "last time a player scored 40 against the lakers" and "closest games of
2024-25" on the pinned real data, worked out from the raw game rows."""

from __future__ import annotations

import pandas as pd
import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _execute(query: str):
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query(query)
    assert executed.result_status == "ok", (executed.result_reason, executed.metadata)
    return executed


def test_last_time_a_player_scored_40_against_the_lakers():
    from nbatools.commands._seasons import resolve_career

    start, end = resolve_career("Regular Season")
    frames = []
    for year in range(int(start[:4]), int(end[:4]) + 1):
        season = f"{year}-{str(year + 1)[-2:]}"
        raw = data_read_csv(f"raw/player_game_stats/{season}_regular_season.csv")
        frames.append(raw[(raw.opponent_team_abbr == "LAL") & (raw.pts >= 40)])
    hits = pd.concat(frames)
    hits = hits.assign(day=pd.to_datetime(hits.game_date).dt.date.astype(str))
    last = hits.sort_values(["day", "game_id"]).iloc[-1].game_id
    game = hits[hits.game_id == last].sort_values(["pts", "player_name"], ascending=[False, True])
    expected = [(r.player_name, r.day, int(r.pts)) for r in game.itertuples()]

    executed = _execute("last time a player scored 40 against the lakers")
    board = executed.result.to_dict()["sections"]["leaderboard"]
    shown = [(r["player_name"], str(r["game_date"])[:10], int(r["pts"])) for r in board]
    assert shown == expected


def test_closest_games_of_2024_25():
    raw = data_read_csv("raw/team_game_stats/2024-25_regular_season.csv")
    margins = sorted(raw[raw.wl == "W"].plus_minus.astype(int).tolist())
    finder = _execute("closest games of 2024-25").result.to_dict()["sections"]["finder"]
    shown = [int(row["plus_minus"]) for row in finder]
    assert shown and shown == margins[: len(shown)]
