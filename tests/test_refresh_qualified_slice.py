"""Guard successive fixed-cutoff cohorts against recurring source discrepancies."""

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from tools.cloud_refresh import _validate_schedule_clock
from tools.refresh_qualified_slice import _reconcile_team_minutes


@pytest.mark.parametrize(
    ("status", "seconds_after_source", "valid"),
    [
        ("Scheduled", 1, True),
        ("In Progress", 1, False),
        ("In Progress", 0, True),
        ("Final", 0, False),
        ("Final", -1, True),
    ],
)
def test_source_clock_respects_scheduled_progress_and_final(status, seconds_after_source, valid):
    source = datetime(2026, 12, 5, 22, tzinfo=UTC)
    tipoff = source + timedelta(seconds=seconds_after_source)
    schedule = pd.DataFrame({"status": [status], "game_datetime": [tipoff.isoformat()]})
    if valid:
        _validate_schedule_clock(schedule, source)
    else:
        with pytest.raises(ValueError, match="source time .*tipoff"):
            _validate_schedule_clock(schedule, source)


@pytest.mark.parametrize(
    ("prior_count", "old_clock", "alternate_old_sum", "new_opponent_clock", "expected_error"),
    [
        (240, 48, 240, 53, None),
        (239, 48, 240, 53, "Prior team minutes changed"),
        (240, 48, 239, 53, "Team minutes do not reconcile"),
        (240, 48, 240, 48, "two team sides disagree"),
        (240, 48, 240, None, "two team sides disagree"),
        (240, 53, 265, 53, "Prior game length changed"),
    ],
)
def test_successive_refresh_reconciles_new_and_previously_rounded_team_minutes(
    prior_count, old_clock, alternate_old_sum, new_opponent_clock, expected_error
):
    names = ["GAME_ID", "TEAM_ID"]
    older = ("0022601202", 1610612755)
    newer = ("0022601205", 1610612761)
    index = pd.MultiIndex.from_tuples(
        [older, (older[0], 1610612737), newer, (newer[0], 1610612751)], names=names
    )
    prior = pd.DataFrame(
        {
            "game_id": [older[0], older[0]],
            "team_id": [1610612755, 1610612737],
            "opponent_team_id": [1610612737, 1610612755],
            "minutes": [prior_count, 240],
            "wl": ["W", "L"],
            "pts": [100, 90],
            "plus_minus": [10, -10],
        }
    )
    first_finder = 241 if old_clock == 48 else prior_count
    teams = pd.DataFrame({"MIN": [first_finder, 240, 266, 265]}, index=index).reset_index()
    players = pd.DataFrame({"MIN": [240, 240, 265, 265]}, index=index).reset_index()
    other_teams = pd.DataFrame({"MIN": [old_clock, old_clock, 53, new_opponent_clock]}, index=index)
    other_players = pd.DataFrame(
        {"MIN": [alternate_old_sum, 240, 265, 265]}, index=index
    ).reset_index()
    args = (teams, players, other_teams, other_players, prior, index[2:])
    if expected_error:
        with pytest.raises(ValueError, match=expected_error):
            _reconcile_team_minutes(*args)
        return

    adjustments = _reconcile_team_minutes(*args)
    assert teams["MIN"].tolist() == [240, 240, 265, 265]
    assert [row["finder_player_minutes"] for row in adjustments] == [241, 266]
    assert [row["corroborated_player_minutes"] for row in adjustments] == [240, 265]
