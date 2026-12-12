"""Independent source checks for evidence with narrower scope than team logs."""

from __future__ import annotations

import csv
import json

import pandas as pd
import pytest

from nbatools.data.optional import _channels, national_tv


def schedule():
    return pd.DataFrame(
        [
            dict(
                game_id="0022600001",
                season="2026-27",
                season_type="Regular Season",
                game_date="2026-10-20",
                game_datetime="2026-10-20T19:00:00+00:00",
                status="Final",
                schedule_source="nba_schedule_league_v2",
                schedule_source_sha256="3" * 64,
                source_game_status=3,
                source_postponed_status="N",
                team_a_id=1610612738,
                team_b_id=1610612765,
                home_score=121,
                away_score=113,
                source_home_team_id=1610612765,
                source_away_team_id=1610612738,
                source_is_neutral=0,
                national_tv="NBC; Peacock",
            )
        ]
    )


def test_broadcast_scope():
    official = schedule()
    games = official.assign(team_id=official.team_b_id, opponent_team_id=official.team_a_id)
    assert _channels(games, official, "3" * 64).item() == "NBC; Peacock"
    for source in [
        official.assign(source_game_status=1),
        official.assign(national_tv=""),
        official.assign(schedule_source_sha256="b" * 64),
        official.assign(game_id="0022600050"),
        pd.concat([official, official]),
    ]:
        with pytest.raises(ValueError):
            _channels(games, source, "3" * 64)
    with pytest.raises(ValueError):
        _channels(games.assign(team_id=1610612747), official, "3" * 64)


@pytest.mark.needs_data
def test_national_networks_from_final_schedule(restored_data):
    season = "2026-27_regular_season"
    raw = restored_data / "qualified_slices" / season / "raw"
    with (raw / "schedule" / f"{season}.csv").open() as f:
        networks = {
            row["game_id"].zfill(10): row["national_tv"]
            for row in csv.DictReader(f)
            if row["source_game_status"] == "3"
        }
    if json.loads((raw.parent / "receipt.json").read_text())["through"] == "2026-12-04":
        assert (len(networks), sum(bool(v) for v in networks.values())) == (327, 71)
    teams = pd.read_csv(raw / "team_game_stats" / f"{season}.csv", dtype={"game_id": str})
    teams["game_id"] = teams.game_id.str.zfill(10)
    assert len(teams) == 2 * len(networks)
    channels = national_tv(teams)
    assert channels.tolist() == [networks[k] for k in teams.game_id]
    assert channels.ne("").any() and channels.eq("").any() and not channels.isna().any()
    previous = teams.assign(season="2024-25")
    assert national_tv(previous).isna().all()
    mixed = national_tv(pd.concat([teams.iloc[:2], previous.iloc[:2]]))
    assert mixed.iloc[:2].tolist() == channels.iloc[:2].tolist()
    assert mixed.iloc[2:].isna().all()


def test_playoff_contract_needs_explicit_archive_scope():
    from nbatools.pipeline.official_schedule import official_final_rows

    playoffs = schedule().assign(game_id="0042600001", season_type="Playoffs")
    with pytest.raises(ValueError, match="scope"):
        official_final_rows(playoffs)
    assert len(official_final_rows(playoffs, season_type="Playoffs")) == 1
    with pytest.raises(ValueError):
        official_final_rows(playoffs.assign(game_id="0022600001"), season_type="Playoffs")


@pytest.mark.needs_data
@pytest.mark.parametrize(
    ("suffix", "prefix", "total", "listed"),
    [("regular_season", "00225", 1230, 306), ("playoffs", "00425", 85, 85)],
)
def test_archived_networks_match_both_final_participants(
    restored_data, suffix, prefix, total, listed
):
    raw = restored_data / "raw"
    teams = pd.read_csv(raw / f"team_game_stats/2025-26_{suffix}.csv", dtype={"game_id": str})
    source = raw / "court_sources/2025-26-schedule.json"
    if not source.is_file():
        assert national_tv(teams).isna().all()
        return
    original = json.loads(source.read_bytes())["leagueSchedule"]["gameDates"]
    names = {}
    for day in original:
        for game in day["games"]:
            if game["gameId"].startswith(prefix):
                assert game["gameStatus"] == 3 and game["postponedStatus"] == "N"
                stations = {
                    listing["broadcasterDisplay"]
                    for listing in game["broadcasters"]["nationalBroadcasters"]
                    if listing["broadcasterMedia"] == "tv"
                }
                names[game["gameId"]] = "; ".join(sorted(stations))
    assert len(names) == total and sum(bool(v) for v in names.values()) == listed
    assert len(teams) == 2 * total
    assert national_tv(teams).tolist() == [names[gid] for gid in teams.game_id]
    if prefix == "00225":
        assert names["0022500003"] == names["0022500726"] == "ESPN"
        assert names["0022500622"] == ""
