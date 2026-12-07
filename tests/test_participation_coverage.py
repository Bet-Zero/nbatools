"""Observed population accounting uses production guards, never missing-row DNP."""

import hashlib
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands import entity_resolution
from nbatools.data_source import reset_data_source_cache

pytestmark = pytest.mark.engine
SEASON = "2025-26"
SUFFIX = f"{SEASON}_regular_season.csv"
TEAM = 1610612747
PLAYER = 2544
GENERATION = "coverage-fixture"


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    root = tmp_path / "data/generations" / GENERATION
    shutil.copytree(Path("qa/fixtures/query_engine_sample/data"), root)
    # An independent 82-row controlled population: 60 positive appearances,
    # five explicitly listed DNPs, seventeen unknowns. This is not NBA evidence.
    source_games = pd.read_csv(root / "raw/games" / SUFFIX)
    base = source_games.loc[source_games.home_team_id.eq(TEAM)].iloc[0]
    games = pd.DataFrame([base] * 82).reset_index(drop=True)
    games["game_id"] = range(22510000, 22510082)
    games["game_date"] = pd.date_range("2025-10-21", periods=82).strftime("%Y-%m-%d")
    games.to_csv(root / "raw/games" / SUFFIX, index=False)
    source_players = pd.read_csv(root / "raw/player_game_stats" / SUFFIX)
    identity = source_players[["player_id", "player_name", "season"]].drop_duplicates().copy()
    identity["first_seen"] = range(len(identity))
    identity_path = root / "metadata/player_names.csv"
    identity_path.parent.mkdir(parents=True, exist_ok=True)
    identity.to_csv(identity_path, index=False)
    person = source_players.loc[source_players.player_id.eq(PLAYER)].iloc[0]
    players = pd.DataFrame([person] * 60).reset_index(drop=True)
    players["game_id"] = games.game_id.iloc[:60].to_numpy()
    players["game_date"] = games.game_date.iloc[:60].to_numpy()
    players["team_id"] = TEAM
    players.to_csv(root / "raw/player_game_stats" / SUFFIX, index=False)
    source_teams = pd.read_csv(root / "raw/team_game_stats" / SUFFIX)
    prototype = source_teams.loc[source_teams.team_id.eq(TEAM)].iloc[0]
    teams = pd.DataFrame([prototype] * 82).reset_index(drop=True)
    teams["game_id"] = games.game_id
    teams["game_date"] = games.game_date
    teams["opponent_team_id"] = games.away_team_id
    reciprocal = teams.copy()
    reciprocal["team_id"] = games.away_team_id
    reciprocal["opponent_team_id"] = TEAM
    # The other side of each game is the opponent's own row.
    for own, other in [("team_abbr", "opponent_team_abbr"), ("team_name", "opponent_team_name")]:
        reciprocal[own], reciprocal[other] = teams[other], teams[own]
    reciprocal["is_home"], reciprocal["is_away"] = teams.is_away, teams.is_home
    reciprocal["wl"] = teams.wl.map({"W": "L", "L": "W"})
    teams = pd.concat([teams, reciprocal], ignore_index=True)
    teams.to_csv(root / "raw/team_game_stats" / SUFFIX, index=False)
    availability = (
        games.iloc[60:65][["game_id", "game_date"]]
        .copy()
        .assign(
            team_id=TEAM,
            player_id=PLAYER,
            player_name="LeBron James",
            season=SEASON,
            season_type="Regular Season",
            participation_state="did_not_play",
            coverage_scope="listed_player_rows_only",
            source="nba_official_finalbox:20251021_GSWLAL",
            source_sha256="a" * 64,
        )
    )
    path = root / "raw/player_game_availability" / SUFFIX
    path.parent.mkdir(parents=True, exist_ok=True)
    availability.to_csv(path, index=False)
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", GENERATION)

    def no_fallback_scan(*args, **kwargs):
        raise AssertionError("Coverage report must not scan historical player files")

    monkeypatch.setattr(entity_resolution, "data_glob", no_fallback_scan)

    def bind():
        entries = []
        for file in sorted(root.rglob("*.csv")):
            raw = file.read_bytes()
            entries.append(
                dict(
                    path=file.relative_to(root).as_posix(),
                    size_bytes=len(raw),
                    sha256=hashlib.sha256(raw).hexdigest(),
                )
            )
        raw = json.dumps(dict(generation_id=GENERATION, files=entries)).encode()
        target = root / "metadata/generation_manifest.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        reset_data_source_cache()
        return hashlib.sha256(raw).hexdigest()

    yield root, games, bind
    reset_data_source_cache()
