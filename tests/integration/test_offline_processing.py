"""Rebuild a complete slice in a disposable directory using only restored raw inputs."""

import shutil
from pathlib import Path

import pandas as pd
import pytest

from nbatools.pipeline import (
    build_game_features,
    build_league_season_stats,
    build_player_game_features,
    build_schedule_context_features,
    build_team_game_features,
    validate_raw,
)


@pytest.mark.needs_data
def test_rebuild_playoffs_from_raw(tmp_path, monkeypatch, restored_data):
    source = restored_data
    season, kind = "2025-26", "Playoffs"
    name = f"{season}_playoffs.csv"
    for original in (source / "raw").glob(f"*/{name}"):
        copy = tmp_path / "data" / original.relative_to(source)
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, copy)
    rosters = Path("raw/rosters") / f"{season}.csv"
    (tmp_path / "data" / rosters.parent).mkdir(exist_ok=True)
    shutil.copyfile(source / rosters, tmp_path / "data" / rosters)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NBATOOLS_DATA_GENERATION", raising=False)
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("DATA_SOURCE", "local")
    for step in (
        build_team_game_features,
        build_game_features,
        build_player_game_features,
        build_schedule_context_features,
        build_league_season_stats,
    ):
        step.run(season, kind)
    validate_raw.run(season, kind)

    def read(table):
        return pd.read_csv(Path("data") / table / name)

    games = read("raw/games")
    teams = read("raw/team_game_stats")
    assert games.game_id.is_unique
    assert len(teams) == 2 * len(games)
    assert set(read("processed/game_features").game_id) == set(games.game_id)
    assert len(read("processed/team_game_features")) == len(teams)
    assert len(read("processed/player_game_features")) == len(read("raw/player_game_stats"))
    league = read("processed/league_season_stats").iloc[0]
    assert league.games == len(games)
    assert league.avg_fg3_pct == pytest.approx(teams.fg3m.sum() / teams.fg3a.sum())
    assert league.avg_pts == pytest.approx(teams.pts.mean())
    # A corrupt copy must fail validation even when processing has already succeeded.
    pd.concat([games, games.iloc[:1]]).to_csv(Path("data/raw/games") / name, index=False)
    with pytest.raises(ValueError, match="Duplicate game_id"):
        validate_raw.run(season, kind)


@pytest.mark.needs_data
def test_restored_generation_matches_inventory(restored_data):
    import hashlib
    import json

    from nbatools.data.data_source import data_read_csv
    from nbatools.data.qualified_slices import served_slices

    manifest = json.loads((restored_data / "metadata/generation_manifest.json").read_text())
    assert manifest["files"]
    for entry in manifest["files"]:
        path = restored_data / entry["path"]
        assert path.stat().st_size == entry["size_bytes"], path
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], path

    if restored_data.parent.name != "generations":
        return
    assert manifest["generation_id"] == restored_data.name
    slices = served_slices()
    for path in (restored_data / "qualified_slices").glob("*/receipt.json"):
        receipt = json.loads(path.read_text())
        assert slices[receipt["season"], receipt["season_type"]] == receipt
        games = data_read_csv(f"raw/games/{path.parent.name}.csv", dtype={"game_id": str})
        assert games.game_id.is_unique and len(games) > 0
        assert games.game_date.max() == receipt["through"]
