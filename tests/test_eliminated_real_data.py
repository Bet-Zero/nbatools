""" "who eliminated the celtics in 2023" on the pinned real data (2026-12-11):
the Celtics' 2022-23 playoff series, with the one they lost to Miami 3-4 in
the conference finals (public record), and Boston's last game in the raw rows
against Miami."""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def test_who_eliminated_the_celtics_in_2023():
    from nbatools.query_service import execute_natural_query

    executed = execute_natural_query("who eliminated the celtics in 2023")
    assert executed.result_status == "ok", executed.result_reason
    series = executed.result.to_dict()["sections"]["series"]
    lost = [s for s in series if s["result"] == "Lost"]
    assert [(s["opponent_team_abbr"], s["wins"], s["losses"]) for s in lost] == [("MIA", 3, 4)]

    raw = data_read_csv("raw/player_game_stats/2022-23_playoffs.csv")
    boston = raw[raw.team_abbr == "BOS"].sort_values("game_date")
    assert boston.iloc[-1]["opponent_team_abbr"] == "MIA"


def test_who_knocked_a_team_out_with_no_year_is_the_latest_playoffs():
    """With no year: the latest served playoffs, for a team whose last game
    there was a loss, worked out from the raw rows."""
    from nbatools.commands._seasons import default_end_season
    from nbatools.query_service import execute_natural_query

    season = default_end_season("Playoffs")
    raw = data_read_csv(f"raw/team_game_stats/{season}_playoffs.csv")
    last = raw.sort_values(["game_date", "game_id"]).groupby("team_abbr").tail(1)
    losers = last[last.wl == "L"].sort_values("team_abbr")
    row = losers.iloc[0]
    nickname = str(row.team_name).split()[-1].lower()
    executed = execute_natural_query(f"who knocked the {nickname} out")
    assert executed.result_status == "ok", executed.result_reason
    assert executed.metadata.get("season") == season
    series = executed.result.to_dict()["sections"]["series"]
    lost = [s for s in series if s["result"] == "Lost"]
    assert [s["opponent_team_abbr"] for s in lost] == [row.opponent_team_abbr]
