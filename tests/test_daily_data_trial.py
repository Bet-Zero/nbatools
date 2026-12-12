"""Failure and recovery checks for the read-only daily lane."""

from datetime import date, timedelta

import pandas as pd
import pytest

from tests.test_official_schedule import normalized
from tools.daily_data_trial import (
    ADDITIVE,
    CONFIRMED_TURNOVERS,
    PLAYER,
    SIDE,
    check_slate,
    reconcile_boxes,
)


def test_partial_slate_and_lost_game_hold_until_complete():
    schedule = normalized()
    # Use one pending game with known teams and leave later fixtures out of the window.
    final = schedule.loc[schedule.status.eq("Final")].iloc[:1]
    pending = schedule.loc[schedule.status.eq("Scheduled") & schedule.team_a_id.notna()].iloc[:1]
    day = date.fromisoformat(pending.game_date.item()) + timedelta(days=1)
    partial = pd.concat([final, pending], ignore_index=True)
    observed = {"games_due": {"missing_due_game_ids": []}, "missing_team_or_player_sides": []}
    with pytest.raises(ValueError, match=str(pending.game_id.item())):
        check_slate(partial, partial, observed, day)
    with pytest.raises(ValueError, match="lost"):
        check_slate(final, partial, observed, day)
    recovered = partial.copy()
    pos = recovered.index[-1]
    recovered.loc[pos, ["status", "source_game_status", "home_score", "away_score"]] = [
        "Final",
        3,
        115,
        108,
    ]
    assert check_slate(recovered, partial, observed, day) == pending.game_date.item()
    day_off = day + timedelta(days=1)
    assert check_slate(recovered, recovered, observed, day_off) == pending.game_date.item()


@pytest.mark.parametrize("damage", ["duplicate", "missing_side", "new_revision", None])
def test_box_score_failures_and_confirmed_correction(tmp_path, damage):
    stats = dict.fromkeys(ADDITIVE, 0)
    team, player, prior_team, prior_player = [], [], [], []
    for (game, team_id, person), (archive, confirmed) in CONFIRMED_TURNOVERS.items():
        box = dict(stats, GAME_ID=game, TEAM_ID=team_id, TOV=confirmed, MIN=240)
        line = dict(box, PLAYER_ID=person, MIN=30)
        team.append(box)
        player.append(dict(line, TOV=archive))
        prior_team.append(box)
        prior_player.append(line)
    team, player = pd.DataFrame(team), pd.DataFrame(player)
    prior_team = pd.DataFrame(prior_team).set_index(SIDE).rename(columns=str.lower)
    prior_player = pd.DataFrame(prior_player).set_index(PLAYER).rename(columns=str.lower)
    prior_team["minutes"] = prior_team["min"]
    prior_player["minutes"] = prior_player["min"]
    report = {}
    if damage == "duplicate":
        player = pd.concat([player, player.iloc[:1]], ignore_index=True)
        error = "Duplicate player"
    elif damage == "missing_side":
        team = team.iloc[1:]
        error = "sides differ"
    elif damage == "new_revision":
        player.loc[0, "TOV"] = 4
        error = "New revision conflicts"
    if damage:
        with pytest.raises(ValueError, match=error):
            reconcile_boxes(team, player, prior_team, prior_player, "a" * 40, tmp_path, report)
        if damage == "new_revision":
            assert report["source_reconciliations"][0]["kept"] == 3
            assert report["source_reconciliations"][0]["archive"] == 4
    else:
        _, retained = reconcile_boxes(
            team, player, prior_team, prior_player, "a" * 40, tmp_path, report
        )
        assert retained.TOV.tolist() == [3, 2]
        assert player.TOV.tolist() == [2, 1]
        assert report["changed_prior_player_rows"] == []
