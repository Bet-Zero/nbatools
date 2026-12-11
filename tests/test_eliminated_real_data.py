""" "who eliminated the celtics in 2023" on the pinned real data (2026-12-11):
the Celtics' 2022-23 playoff series, with the one they lost to Miami 3-4 in
the conference finals (public record), and the last game in the raw rows a
Boston loss to Miami."""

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
    assert (boston.iloc[-1].opponent_team_abbr, boston.iloc[-1].wl) == ("MIA", "L")
