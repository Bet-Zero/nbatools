"""Measure the required coverage gap against the incumbent's pinned December 5 core."""

import json
import sys
from contextlib import chdir
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pandas as pd

from nbatools.commands.pipeline import (
    pull_games,
    pull_player_game_stats,
    pull_schedule,
    pull_team_game_stats,
)
from nbatools.commands.validation_control import DATASET_SPECS, build_slice_manifest
from tools.cloud_refresh import _retained_core_frames
from tools.readiness_refresh import KIND, SEASON, git_blob

ROOT = Path.cwd()
EVIDENCE = ROOT / "working/nba-tools-completion-program/source-evidence/w9-current-281-20261129"
SUFFIX = "2026-27_regular_season.csv"
PERIOD_FAMILIES = ("player_game_period_stats", "team_game_period_stats")


def analyze(originals, stage):
    revision = json.loads((EVIDENCE / "core-reconciliation-20261205.json").read_bytes())
    retained = {}
    for name, source in (
        ("schedule", "schedule"),
        ("finder", "finder"),
        ("players", "player_logs"),
    ):
        body = (originals / f"incumbent-{name}.json").read_bytes()
        pin = revision["latest_core_sources"][source]
        if sha256(body).hexdigest() != pin["sha256"] or git_blob(body) != pin["blob"]:
            raise ValueError("Incumbent original differs from exact prior core receipt")
        retained[name] = body
    teams, players = _retained_core_frames(SEASON, retained["finder"], retained["players"])
    with ZipFile(EVIDENCE / "current281-originals.zip") as archive:
        reference = json.loads(archive.read("sources.json"))["held_repo_archives"]["prior_periods"]
    period_archive = ROOT / reference["repo_relative_path"]
    if sha256(period_archive.read_bytes()).hexdigest() != reference["sha256"]:
        raise ValueError("Original held period baseline differs")
    stage.mkdir(parents=True, exist_ok=False)
    with chdir(stage):
        pull_games.run(SEASON, KIND, raw_frame=teams)
        pull_schedule.run(SEASON, KIND, official_original=retained["schedule"])
        pull_team_game_stats.run(SEASON, KIND, raw_frame=teams)
        pull_player_game_stats.run(SEASON, KIND, raw_frame=players)
        period_games = {}
        with ZipFile(period_archive) as archive:
            held = json.loads(archive.read("data/metadata/development_snapshot.json"))
            for family in PERIOD_FAMILIES:
                path = Path("data/raw", family, SUFFIX)
                raw = archive.read(path.as_posix())
                if sha256(raw).hexdigest() != held["files"][path.as_posix()]:
                    raise ValueError("Held period CSV differs from its original hash")
                path.parent.mkdir(parents=True, exist_ok=False)
                path.write_bytes(raw)
                period_games[family] = set(pd.read_csv(path).game_id)
        scope = {"games", "schedule", "team_game_stats", "player_game_stats", *PERIOD_FAMILIES}
        specs = tuple(spec for spec in DATASET_SPECS if spec.name in scope)
        receipt = build_slice_manifest(
            SEASON, KIND, specs=specs, generation_id="w9-coverage-diagnostic"
        )
    actual_games = set(pd.read_csv(stage / "data/raw/games" / SUFFIX).game_id)
    return {
        "incumbent_revision": revision["mirror_revision"],
        "retained_period_archive_sha256": reference["sha256"],
        "nba_due_final_games": len(actual_games),
        "diagnostic_scope": (
            "native standard windows, separate from exact source-listed overtime populations"
        ),
        "datasets": {
            dataset["name"]: {
                "validation": dataset["validation"],
                "row_count": dataset["row_count"],
                "coverage_state": dataset["coverage"]["state"],
                "required_keys": dataset["coverage"]["expected_keys"],
                "missing_keys": len(dataset["coverage"]["missing_keys"]),
                "missing_windows": dataset["coverage"]["missing_windows"],
                "games_without_any_period_rows": (
                    len(actual_games - period_games[dataset["name"]])
                    if dataset["name"] in PERIOD_FAMILIES
                    else None
                ),
            }
            for dataset in receipt["datasets"]
        },
        "production_writes": 0,
    }


if __name__ == "__main__":
    originals, stage, output = (Path(value).resolve() for value in sys.argv[1:])
    output.write_text(json.dumps(analyze(originals, stage), indent=2, sort_keys=True) + "\n")
