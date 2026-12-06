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
    ("prior_count", "alternate_old_sum", "expected_error"),
    [
        (240, 240, None),
        (239, 240, "Prior team minutes changed"),
        (240, 239, "Team minutes do not reconcile"),
    ],
)
def test_successive_refresh_reconciles_new_and_previously_rounded_team_minutes(
    prior_count, alternate_old_sum, expected_error
):
    names = ["GAME_ID", "TEAM_ID"]
    older = ("0022601202", 1610612755)
    newer = ("0022601205", 1610612761)
    index = pd.MultiIndex.from_tuples([older, newer], names=names)
    prior = pd.Series([prior_count], index=index[:1])
    teams = pd.DataFrame({"MIN": [241, 266]}, index=index).reset_index()
    players = pd.DataFrame({"MIN": [240, 265]}, index=index).reset_index()
    other_teams = pd.DataFrame({"MIN": [48, 53]}, index=index)
    other_players = pd.DataFrame({"MIN": [alternate_old_sum, 265]}, index=index).reset_index()
    args = (teams, players, other_teams, other_players, prior, index[1:])
    if expected_error:
        with pytest.raises(ValueError, match=expected_error):
            _reconcile_team_minutes(*args)
        return

    adjustments = _reconcile_team_minutes(*args)
    assert teams["MIN"].tolist() == [240, 265]
    assert [row["finder_player_minutes"] for row in adjustments] == [241, 266]
    assert [row["corroborated_player_minutes"] for row in adjustments] == [240, 265]
