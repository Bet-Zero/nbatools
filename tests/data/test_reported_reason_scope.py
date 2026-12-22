"""Reported rest must be complete for the selected absent player on the correct side."""

import pandas as pd
import pytest

from nbatools.data.participation import absence_reasons as reasons


def test_match_context_while_preserving_unknowns(monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "local")
    rows = pd.DataFrame(
        dict(
            game_id=["0000000001", "0000000002", "0000000003", "0000000004"],
            team_id=3,
            season="2025-26",
            season_type="Regular Season",
            game_date=pd.to_datetime(["2025-10-21", "2025-10-24", "2025-10-26", "2025-10-29"]),
        ),
        index=[7, 6, 5, 4],
    )
    observations = rows.assign(
        player_id=42,
        reported_reason=["reported_rest", "reported_other", "unknown", "reported_rest"],
    )
    observations.loc[4, "game_date"] = pd.Timestamp("2025-10-27")
    monkeypatch.setattr(reasons, "load_observations", lambda *_: observations)
    assert reasons.reported_rest(41, rows).isna().all()
    assert reasons.reported_rest(42, rows.assign(team_id=4)).isna().all()
    assert reasons.reported_rest(42, rows.assign(season_type="Playoffs")).isna().all()
    check = reasons.reported_rest(42, rows)
    assert check.index.equals(rows.index) and check[7] and not check[6]
    assert check.iloc[2:].isna().all()


@pytest.mark.needs_data
def test_complete_doncic_absence_reasons_and_missing_coverage(restored_data):
    path = restored_data / "raw"
    fname = "2025-26_regular_season.csv"
    player = pd.read_csv(path / "player_game_stats" / fname, dtype={"game_id": str})
    teams = pd.read_csv(path / "team_game_stats" / fname, dtype={"game_id": str})
    reasons_raw = pd.read_csv(path / "player_game_absence_reasons" / fname, dtype={"game_id": str})
    lakers = teams[teams.team_abbr.eq("LAL")]
    absent = lakers[~lakers.game_id.isin(player.loc[player.player_id.eq(1629029), "game_id"])]
    assert len(absent) == 18
    assert set(absent.game_id) == set(reasons_raw.game_id.str.zfill(10))
    assert reasons_raw.player_id.eq(1629029).all()
    assert not reasons_raw.reason_text.str.fullmatch("Rest", case=False).any()
    answers = reasons.reported_rest(1629029, absent)
    assert answers.notna().all() and not answers.any()
    assert reasons.reported_rest(2544, lakers).isna().all()
