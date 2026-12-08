"""Team record wording against the real 1996-97+ data.

Companion to ``test_c1_team_with_without_wording.py`` (fixture). Expected
values are public record (the 2022-23 Nuggets went 16-4 in the playoffs; the
2015-16 Cavaliers beat the Warriors 4-3 in the Finals) or are counted from the
raw ``team_game_stats`` rows, never from the code under test.
"""

from __future__ import annotations

import pytest

from nbatools.data_source import data_read_csv

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


def _run(query: str):
    from nbatools.query_service import execute_natural_query

    result = execute_natural_query(query)
    assert result.result_status == "ok", (query, result.result_reason, result.result.notes)
    return result


def test_playoff_run_is_the_postseason_record():
    result = _run("Nuggets 2023 playoff run")
    assert result.route == "team_record"
    (summary,) = result.result.to_dict()["sections"]["summary"]
    assert (summary["wins"], summary["losses"]) == (16, 4)


def test_who_won_the_finals_names_the_champion():
    result = _run("who won the 2016 finals")
    (row,) = result.result.to_dict()["sections"]["leaderboard"]
    assert row["team_abbr"] == "CLE"
    assert row["finals_score"] == "4-3"


def test_all_time_head_to_head_matches_raw_rows():
    from nbatools.commands._seasons import int_to_season, resolve_career, season_to_int

    start, end = resolve_career("Regular Season")
    wins = losses = 0
    for year in range(season_to_int(start), season_to_int(end) + 1):
        season = int_to_season(year)
        try:
            frame = data_read_csv(f"raw/team_game_stats/{season}_regular_season.csv")
        except FileNotFoundError:
            continue
        rows = frame[(frame["team_abbr"] == "LAL") & (frame["opponent_team_abbr"] == "LAC")]
        wins += int((rows["wl"] == "W").sum())
        losses += int((rows["wl"] == "L").sum())

    result = _run("lakers vs clippers all time")
    assert result.route == "team_matchup_record"
    lakers = next(
        row
        for row in result.result.to_dict()["sections"]["summary"]
        if row["team_name"] == "Los Angeles Lakers"
    )
    assert (lakers["wins"], lakers["losses"]) == (wins, losses)
