"""Build a separate, immutable local generation with a bounded court evidence replay.

Usage: python -m tools.qualify_optional --base GENERATION_DIR --manifest-sha256 SHA
--work NEW_DIR [--rotation RETAINED_JSON]. Only the omitted rotation uses the network.
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
from pathlib import Path
from zipfile import ZipFile

import pandas as pd

from nbatools.data.court_evidence import matched_stints, validate_events, validate_units
from nbatools.data.generation_manifest import MANIFEST_PATH, plan_object_reuse
from nbatools.data.validation.source_invariants import (
    CDN_PBP_SOURCE,
    apply_play_by_play_trust_decisions,
    expected_game_terminal_states,
)
from nbatools.pipeline.generation_publication import (
    _write_generation_manifest,
    validate_staged_generation,
)
from nbatools.pipeline.local_snapshot import check_tree, digest
from nbatools.pipeline.pull_league_lineup_viz import normalize_league_lineup_viz
from nbatools.pipeline.pull_play_by_play_events import normalize_play_by_play_events
from nbatools.pipeline.structured_participation import _table
from tools.cloud_nba_archive import MIRROR, fetch_capture

SOURCE_DIR = Path(__file__).resolve().parents[1] / "data/reference/cloud-operations"
REVISION = "8f7471992ca43b66f31830cd3f5a8ae6f207c17f"
ROTATION_SHA = "b46fb13dde0ea9b2aaf288f862007553c659fd76aa36f04ed142d39418768359"
SEASON, KIND = "2025-26", "Regular Season"
SUFFIX = "2025-26_regular_season"
GAME_ID = "0022500003"
SOURCE_ROOT = f"raw/court_sources/{SUFFIX}"
TEAM_PATH = f"raw/team_game_stats/{SUFFIX}.csv"
PLAYER_PATH = f"raw/player_game_stats/{SUFFIX}.csv"


def retained(name, paths):
    receipt = json.loads((SOURCE_DIR / f"{name}-archive-receipt.json").read_bytes())
    path = SOURCE_DIR / f"{name}-archive-staging.zip"
    if digest(path) != receipt["durable_bundle"]["sha256"]:
        raise ValueError("Retained source bundle changed")
    with ZipFile(path) as zipped:
        sources = [zipped.read(p) for p in paths]
    return receipt, sources


def write(stage, name, content):
    path = stage / name
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as stream:
        stream.write(content)


def stage_inputs(stage: Path, rotation: Path) -> dict:
    """Recompute both normalized tables and bind all inputs to the paired original boxes."""

    def boxes(name):
        data = pd.read_csv(stage / name, dtype={"game_id": str})
        if not data.season.eq(SEASON).all() or not data.season_type.eq(KIND).all():
            raise ValueError("Box scope differs from retained evidence")
        data["game_id"] = data.game_id.str.zfill(10)
        return data

    players = boxes(PLAYER_PATH)
    teams = boxes(TEAM_PATH)
    group = players[players.game_id.eq(GAME_ID)]
    sides = teams[teams.game_id.eq(GAME_ID)]

    def binding(*names):
        return {name: digest(stage / name) for name in (TEAM_PATH, PLAYER_PATH, *names)}

    lineup_raw = f"{SOURCE_ROOT}/lineups.json"
    lineup_csv = f"raw/league_lineup_viz/{SUFFIX}.csv"
    receipt, (original, canonical) = retained("lineup", ["source.json", lineup_csv])
    source = json.loads(original)
    if source["parameters"] != receipt["parameters"]:
        raise ValueError("Unexpected lineup scope")
    units = normalize_league_lineup_viz(
        _table(source, "LeagueLineupViz"),
        season=SEASON,
        season_type=KIND,
        unit_size=source["parameters"]["GroupQuantity"],
        minute_minimum=source["parameters"]["MinutesMin"],
        source_pull_date=receipt["downloaded_at"][:10],
    )
    if units.to_csv(index=False).encode() != canonical:
        raise ValueError("Lineup table differs from reviewed source replay")
    validate_units(units, players)
    write(stage, lineup_raw, original)
    write(stage, lineup_csv, canonical)
    lineups = dict(
        dependencies=binding(lineup_raw, lineup_csv),
        source=receipt["source_url"],
        attribution=receipt["attribution"],
        rows=len(units),
        unit_size=int(units.unit_size.iloc[0]),
        minute_minimum=int(units.minute_minimum.iloc[0]),
    )

    original_name = "data/raw/play_by_play_events_sources/cdn-game-original.csv"
    cdn_raw = f"{SOURCE_ROOT}/{GAME_ID}-cdn.csv"
    events_csv = f"raw/play_by_play_events/{SUFFIX}.csv"
    receipt, (original,) = retained("cdn", [original_name])
    inputs = pd.read_csv(io.BytesIO(original), dtype=str, keep_default_na=False)
    if receipt["game_id"] != GAME_ID or not inputs.gameId.str.zfill(10).eq(GAME_ID).all():
        raise ValueError("Retained timeline has unexpected game IDs")
    table = normalize_play_by_play_events(
        inputs,
        season=SEASON,
        season_type=KIND,
        source=CDN_PBP_SOURCE,
        source_schema_version=receipt["schema"],
        source_pull_date=receipt["collected_at"][:10],
    )
    table, decisions = apply_play_by_play_trust_decisions(
        table, expected_game_terminal_states(sides)
    )
    table["game_id"] = table.game_id.str.zfill(10)
    if len(table) != receipt["rows"] or any(decisions.values()):
        raise ValueError("Missing events or incomplete game")
    validate_events(table, sides, group)
    write(stage, cdn_raw, original)
    write(stage, events_csv, table.to_csv(index=False).encode())
    events = dict(
        dependencies=binding(cdn_raw, events_csv),
        source=receipt["archive_url"],
        attribution=receipt["attribution"],
        rows=len(table),
        game_ids=[GAME_ID],
    )

    rotation_raw = f"{SOURCE_ROOT}/{GAME_ID}-rotation.json"
    if rotation.is_symlink() or digest(rotation) != ROTATION_SHA:
        raise ValueError("GameRotation source SHA-256 differs")
    stints = matched_stints(json.loads(rotation.read_bytes()), sides, group)
    write(stage, rotation_raw, rotation.read_bytes())
    rotations = dict(
        dependencies=binding(rotation_raw),
        game_ids=[GAME_ID],
        rows=len(stints),
        source=f"https://raw.githubusercontent.com/{MIRROR}/{REVISION}/nba_stats/json/gamerotation/2026/{GAME_ID}.json",
        attribution="SportsDataverse, CC BY 4.0, from NBA Stats",
    )
    proof = dict(lineups=lineups, events=events, rotations=rotations)
    write(
        stage,
        f"metadata/court-sources/{SUFFIX}.json",
        json.dumps(proof, sort_keys=True, indent=2).encode(),
    )
    return proof


def qualify(base: Path, manifest_sha256: str, work: Path, rotation: Path | None = None) -> dict:
    previous = check_tree(base, manifest_sha256)
    if work.resolve().is_relative_to(base.resolve()):
        raise ValueError("Work directory must be outside the original snapshot")
    work.mkdir(parents=True, exist_ok=False)
    if rotation is None:
        rotation = work / "rotation.json"
        fetch_capture(
            f"nba_stats/json/gamerotation/2026/{GAME_ID}.json",
            rotation,
            REVISION,
            direct_200=True,
            max_body_bytes=100_000,
        )
    stage = work / "unvalidated"
    shutil.copytree(base, stage)
    proof = stage_inputs(stage, rotation)
    (stage / MANIFEST_PATH).unlink()
    path = _write_generation_manifest(stage, "court-unvalidated")
    candidate = json.loads(path.read_bytes())
    generation = "court-" + digest(path)[:24]
    candidate["generation_id"] = generation
    manifest, footprint = plan_object_reuse(candidate, previous)
    path.write_bytes(manifest)
    validate_staged_generation(stage, generation)
    destination = work / "data/generations" / generation
    destination.parent.mkdir(parents=True)
    stage.rename(destination)
    summary = dict(
        base_generation=base.name,
        manifest_sha256=manifest_sha256,
        candidate=footprint,
        sources=proof,
        production_writes=0,
    )
    write(work, "qualification.json", json.dumps(summary, sort_keys=True, indent=2).encode())
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "work", "rotation"):
        parser.add_argument("--" + key, type=Path, required=key != "rotation")
    parser.add_argument("--manifest-sha256", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))


if __name__ == "__main__":
    main()
