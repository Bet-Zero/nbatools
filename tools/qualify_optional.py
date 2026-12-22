"""Build a separate, immutable local generation with a bounded court evidence replay.

Usage: python -m tools.qualify_optional --base GENERATION_DIR --manifest-sha256 SHA
--work NEW_DIR [--captures DIR | --rotation RETAINED_JSON]. Omit both options to
fetch the pinned archive (20 MB bound), schedule (8 MB) and two 100 KB rotations. Supply
the resulting captures directory for offline replay, or one original rotation
for the smaller retained 0022500003-only replay.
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
from nbatools.pipeline.official_schedule import (
    normalize_official_schedule,
    validate_schedule_game_coverage,
    validate_schedule_team_coverage,
)
from nbatools.pipeline.pull_league_lineup_viz import normalize_league_lineup_viz
from nbatools.pipeline.pull_play_by_play_events import normalize_play_by_play_events
from nbatools.pipeline.structured_participation import _table
from tools.cloud_cdn_archive import ARCHIVE_SHA256, ARCHIVE_URL, _download, selected_sources
from tools.cloud_nba_archive import MIRROR, fetch_capture

SOURCE_DIR = Path(__file__).resolve().parents[1] / "data/reference/cloud-operations"
REVISION = "8f7471992ca43b66f31830cd3f5a8ae6f207c17f"
SCHEDULE_SHA = "b0a0bdcad7eefb7b240fc51be20776caf588191eab335b89f78114e55320d210"
SCHEDULE_PATH = "nba_stats/json/scheduleleaguev2/2026.json"
ROTATION_SHA = {
    "0022500003": "b46fb13dde0ea9b2aaf288f862007553c659fd76aa36f04ed142d39418768359",
    "0022500622": "d413a081e7037e993bc6ac65164d7c72a2489f69b963f2dcdc36dceb8f6da379",
}
# The double-overtime game also has a rotation capture, but the sum of credited
# stint differentials disagrees with both player boxes. It qualifies for events only.
EVENT_ROWS = {"0022500003": 605, "0022500622": 499, "0022500726": 646}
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


def stage_broadcasts(stage: Path, capture: Path, proof: dict):
    if capture.is_symlink() or digest(capture) != SCHEDULE_SHA:
        raise ValueError("Official broadcast schedule SHA-256 differs")
    data = capture.read_bytes()
    source = f"raw/court_sources/{SEASON}-schedule.json"
    write(stage, source, data)
    for kind, suffix in ((KIND, SUFFIX), ("Playoffs", f"{SEASON}_playoffs")):
        schedule = normalize_official_schedule(data, SEASON, season_type=kind)
        team = f"raw/team_game_stats/{suffix}.csv"
        games = f"raw/games/{suffix}.csv"
        validate_schedule_team_coverage(schedule, pd.read_csv(stage / team), season_type=kind)
        validate_schedule_game_coverage(schedule, pd.read_csv(stage / games), season_type=kind)
        if not schedule.status.eq("Final").all():
            raise ValueError("Archive has unfinished games")
        table = f"raw/court_sources/{suffix}/broadcasts.csv"
        write(stage, table, schedule.to_csv(index=False).encode())
        broadcasts = dict(
            source=f"https://raw.githubusercontent.com/{MIRROR}/{REVISION}/{SCHEDULE_PATH}",
            attribution="SportsDataverse, CC BY 4.0, from NBA ScheduleLeagueV2",
            dependencies={name: digest(stage / name) for name in (source, team, games, table)},
            rows=len(schedule),
            listed=int(schedule.national_tv.ne("").sum()),
        )
        if kind == KIND:
            proof["broadcasts"] = broadcasts
        else:
            write(
                stage,
                f"metadata/court-sources/{suffix}.json",
                json.dumps(dict(broadcasts=broadcasts), sort_keys=True, indent=2).encode(),
            )


def event_boxes(stage):
    def boxes(name):
        data = pd.read_csv(stage / name, dtype={"game_id": str})
        if not data.season.eq(SEASON).all() or not data.season_type.eq(KIND).all():
            raise ValueError("Box scope differs from retained evidence")
        data["game_id"] = data.game_id.str.zfill(10)
        return data

    return boxes(TEAM_PATH), boxes(PLAYER_PATH)


def stage_events(stage, originals, receipt, teams, players):
    """Replay the original ordered scoring facts against both sets of final boxes."""
    events_csv = f"raw/play_by_play_events/{SUFFIX}.csv"
    tables = []
    for gid, content in originals.items():
        inputs = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
        if not inputs.gameId.str.zfill(10).eq(gid).all() or len(inputs) != EVENT_ROWS[gid]:
            raise ValueError("Retained timeline has unexpected game IDs or row count")
        tables.append(
            normalize_play_by_play_events(
                inputs,
                season=SEASON,
                season_type=KIND,
                source=CDN_PBP_SOURCE,
                source_schema_version=receipt["schema"],
                source_pull_date=receipt["collected_at"][:10] if gid == GAME_ID else "2026-12-12",
            )
        )
        write(stage, f"{SOURCE_ROOT}/{gid}-cdn.csv", content)
    sides = teams[teams.game_id.isin(originals)]
    table, decisions = apply_play_by_play_trust_decisions(
        pd.concat(tables, ignore_index=True), expected_game_terminal_states(sides)
    )
    table["game_id"] = table.game_id.str.zfill(10)
    if any(decisions.values()):
        raise ValueError("Missing events or incomplete game")
    validate_events(table, sides, players[players.game_id.isin(originals)])
    write(stage, events_csv, table.to_csv(index=False).encode())
    return dict(
        dependencies={
            name: digest(stage / name)
            for name in (
                TEAM_PATH,
                PLAYER_PATH,
                events_csv,
                *(f"{SOURCE_ROOT}/{gid}-cdn.csv" for gid in originals),
            )
        },
        source=receipt["archive_url"],
        attribution=receipt["attribution"],
        rows=len(table),
        game_ids=list(originals),
    )


def stage_inputs(stage: Path, rotation: Path | None, captures: Path | None) -> dict:
    """Recompute both normalized tables and bind all inputs to the paired original boxes."""

    teams, players = event_boxes(stage)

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
    receipt, (original,) = retained("cdn", [original_name])
    if receipt["game_id"] != GAME_ID or receipt["archive_sha256"] != ARCHIVE_SHA256:
        raise ValueError("Unexpected retained CDN archive")
    if captures is None:
        originals = {GAME_ID: original}
        files = {GAME_ID: rotation}
    else:
        archive = captures / "cdnnba_2025.tar.xz"
        if archive.is_symlink() or archive.stat().st_size > 20_000_000:
            raise ValueError("Oversized or linked archive")
        originals = selected_sources(archive.read_bytes(), EVENT_ROWS)
        if originals[GAME_ID] != original:
            raise ValueError("Archived game differs from the retained capture")
        files = {gid: captures / f"{gid}-rotation.json" for gid in ROTATION_SHA}

    events = stage_events(stage, originals, receipt, teams, players)

    sources = {}
    row_count = 0
    for gid, file in files.items():
        if file.is_symlink() or digest(file) != ROTATION_SHA[gid]:
            raise ValueError("GameRotation source SHA-256 differs")
        stints = matched_stints(
            json.loads(file.read_bytes()),
            teams[teams.game_id.eq(gid)],
            players[players.game_id.eq(gid)],
        )
        write(stage, f"{SOURCE_ROOT}/{gid}-rotation.json", file.read_bytes())
        sources[gid] = (
            f"https://raw.githubusercontent.com/{MIRROR}/{REVISION}/nba_stats/json/gamerotation/2026/{gid}.json"
        )
        row_count += len(stints)
    rotations = dict(
        dependencies=binding(*(f"{SOURCE_ROOT}/{gid}-rotation.json" for gid in files)),
        game_ids=list(files),
        rows=row_count,
        source=sources if len(files) > 1 else sources[GAME_ID],
        attribution="SportsDataverse, CC BY 4.0, from NBA Stats",
    )
    proof = dict(lineups=lineups, events=events, rotations=rotations)
    if captures is not None and (captures / "schedule-2026.json").exists():
        stage_broadcasts(stage, captures / "schedule-2026.json", proof)
    write(
        stage,
        f"metadata/court-sources/{SUFFIX}.json",
        json.dumps(proof, sort_keys=True, indent=2).encode(),
    )
    return proof


def qualify(
    base: Path,
    manifest_sha256: str,
    work: Path,
    rotation: Path | None = None,
    captures: Path | None = None,
) -> dict:
    def prepare(stage):
        inputs = captures
        if rotation is None and inputs is None:
            inputs = work / "captures"
            write(inputs, "cdnnba_2025.tar.xz", _download(ARCHIVE_URL, 20_000_000))
            fetch_capture(SCHEDULE_PATH, inputs / "schedule-2026.json", REVISION, direct_200=True)
            for gid in ROTATION_SHA:
                fetch_capture(
                    f"nba_stats/json/gamerotation/2026/{gid}.json",
                    inputs / f"{gid}-rotation.json",
                    REVISION,
                    direct_200=True,
                    max_body_bytes=100_000,
                )
        return stage_inputs(stage, rotation, inputs)

    return qualify_layer(base, manifest_sha256, work, "court", prepare)


def qualify_layer(base: Path, manifest_sha256: str, work: Path, label: str, prepare) -> dict:
    """Validate every file in a new tree, sharing only the predecessor's immutable objects."""
    previous = check_tree(base, manifest_sha256)
    if work.resolve().is_relative_to(base.resolve()):
        raise ValueError("Work directory must be outside the original snapshot")
    work.mkdir(parents=True, exist_ok=False)
    stage = work / "unvalidated"
    shutil.copytree(base, stage)
    proof = prepare(stage)
    (stage / MANIFEST_PATH).unlink()
    path = _write_generation_manifest(stage, label + "-unvalidated")
    candidate = json.loads(path.read_bytes())
    generation = label + "-" + digest(path)[:24]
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
    for key in ("base", "work"):
        parser.add_argument("--" + key, type=Path, required=True)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--captures", type=Path)
    choice.add_argument("--rotation", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))


if __name__ == "__main__":
    main()
