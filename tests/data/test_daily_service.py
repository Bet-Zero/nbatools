"""Same-season EXP must come from retained, scoped roster observations."""

import json
from datetime import datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from tools import daily_service as service
from tools.daily_data_trial import GameRecoveryError
from tools.daily_handoff import _cache_files
from tools.readiness_refresh import DailyTransport, SourceCache, git_blob

TEAM = 1610612752
GAME = "0022600934"
REVISION = "a" * 40
OLD = "b" * 40
NOW = "2027-03-04T09:00:00Z"
THEN = "2027-02-11T07:00:00Z"


def roster(*rows, team=TEAM):
    return json.dumps(
        dict(
            parameters=dict(TeamID=team, LeagueID="00", Season="2026"),
            resultSets=[
                dict(
                    name="CommonTeamRoster",
                    headers=["TeamID", "SEASON", "LeagueID", "PLAYER_ID", "EXP"],
                    rowSet=[[team, "2026", "00", p, e] for p, e in rows],
                )
            ],
        )
    ).encode()


def renewal(root):
    return SimpleNamespace(
        folder=root / "supplements",
        inventory={"revision_committed_at": NOW},
        revision=REVISION,
        cache=SourceCache(root / "cache", daily=DailyTransport()),
        replay=False,
        read=lambda _: roster((8, "3")),
    )


def games():
    return pd.DataFrame([dict(game_id=GAME, team_id=TEAM, player_id=7, game_date="2027-02-12")])


def test_duplicate_trade_and_contradictory_service_observations():
    catalog = {}
    service._record(catalog, TEAM, roster((7, "R"), (7, "R")), OLD, THEN)
    service._record(catalog, TEAM + 1, roster((7, 0), team=TEAM + 1), REVISION, NOW)
    assert catalog["7"]["team"] == TEAM and catalog["7"]["years"] == 0
    for malformed in (
        roster((7, 1), (7, 0)),
        roster((9, 1), (7, 1)),
        roster((9, -1)),
        roster((9, 0.5)),
        roster((7, 0), team=TEAM + 1),
    ):
        with pytest.raises(ValueError):
            service._record(catalog, TEAM, malformed, REVISION, NOW)
        assert set(catalog) == {"7"}


def test_departed_player_restored_by_verified_game_day_club_and_rechecked_offline(
    tmp_path, monkeypatch
):
    stage = renewal(tmp_path)
    retired = roster((7, "4"))
    prior = pd.DataFrame(columns=["player_id"])
    calls = []

    def commits(url, limit, daily, *, metadata):
        assert metadata and "until=2027-02-12T23:59:59Z" in url
        assert f"path={service.DIRECTORY}/{TEAM}.json" in url and f"sha={REVISION}" in url
        calls.append(url)
        return [dict(sha=OLD, commit=dict(committer=dict(date=THEN)))]

    def read(repo, rev, path, limit, daily):
        assert rev == OLD and path == service._path(TEAM)
        calls.append(rev)
        return retired

    monkeypatch.setattr(service, "_get", commits)
    monkeypatch.setattr(service, "_blob", read)
    report = {}
    earlier = service.previous_service(stage, games(), prior, report)
    assert earlier.iloc[0].experience_years == 4 and earlier.iloc[0].revision == OLD
    assert len(calls) == 2
    fresh = renewal(tmp_path)
    again = service.previous_service(fresh, games(), prior, {})
    pd.testing.assert_frame_equal(again, earlier)
    assert len(calls) == 2
    sources = report["historical_rosters"]
    kept = dict(_cache_files(tmp_path, None))
    assert f"cache/objects/{sources['7']['sha256']}" in kept
    for field, value in (
        ("revision", REVISION),
        ("years", 3),
        ("blob", "c" * 40),
        ("committed", "2028-01-01T00:00:00Z"),
    ):
        with pytest.raises(ValueError):
            service.verify(
                fresh.cache,
                {"7": dict(sources["7"], **{field: value})},
                datetime.fromisoformat(NOW),
            )


def test_incomplete_roster_history_advances_without_synthesizing_experience(tmp_path, monkeypatch):
    prior = pd.DataFrame(columns=["player_id"])
    visited = []

    def commits(url, limit, daily, *, metadata):
        assert metadata
        daily.reserve(1, 300)
        if "until=" in url:
            return []
        return [dict(sha=str(i) * 40, commit=dict(committer=dict(date=THEN))) for i in (1, 2, 3)]

    def directory(revision, name, daily):
        daily.reserve(1, 500)
        visited.append(revision)
        raw = roster((7, "R")) if revision == "3" * 40 else roster((6, "2"))
        return {f"{TEAM}.json": dict(type="blob", size=len(raw), sha=git_blob(raw))}

    def read(repo, rev, path, limit, daily):
        daily.reserve(1, 300)
        return roster((7, "R")) if rev == "3" * 40 else roster((6, "2"))

    monkeypatch.setattr(service, "MAX_LOOKBACK_REQUESTS", 5)
    monkeypatch.setattr(service, "_get", commits)
    monkeypatch.setattr(service, "daily_directory", directory)
    monkeypatch.setattr(service, "_blob", read)
    stage = renewal(tmp_path)
    with pytest.raises(GameRecoveryError, match=GAME):
        service.previous_service(stage, games(), prior, {})
    assert "7" not in stage.cache.data["roster_catalog"] and stage.cache.daily.requests <= 5
    stage = renewal(tmp_path)
    resolved = service.previous_service(stage, games(), prior, {})
    assert stage.cache.daily.requests <= 5 and list(resolved.experience_years) == [0]
    assert visited == ["1" * 40, "2" * 40, "3" * 40]
