""" "who led the celtics in rebounds in their last game of 2024-25" and
"lakers leading scorer last 5 games of 2024-25" on the real data: the team's
last games, worked out from the raw player game rows."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _expected(team: str, stat: str, games: int):
    raw = data_read_csv("raw/player_game_stats/2024-25_regular_season.csv")
    raw = raw[raw.team_abbr == team]
    recent = (
        raw[["game_id", "game_date"]]
        .drop_duplicates()
        .sort_values(["game_date", "game_id"], ascending=False)
        .head(games)["game_id"]
    )
    rows = raw[raw.game_id.isin(recent)]
    return rows.groupby("player_name")[stat].mean().sort_values(ascending=False)


@pytest.mark.parametrize(
    ("query", "team", "stat", "games"),
    [
        ("who led the celtics in rebounds in their last game of 2024-25", "BOS", "reb", 1),
        ("lakers leading scorer last 5 games of 2024-25", "LAL", "pts", 5),
    ],
)
def test_team_last_games_board(query, team, stat, games):
    from nbatools.query_service import execute_natural_query

    expected = _expected(team, stat, games)
    executed = execute_natural_query(query)
    assert executed.result_status == "ok", (executed.result_reason, executed.metadata)
    assert executed.route == "season_leaders"
    rows = executed.result.to_dict()["sections"]["leaderboard"]
    top = expected.iloc[0]
    assert rows[0][f"{stat}_per_game"] == pytest.approx(top, abs=0.05)
    assert rows[0]["player_name"] in set(expected[expected == top].index)
    assert {r["player_name"] for r in rows} <= set(expected.index)
