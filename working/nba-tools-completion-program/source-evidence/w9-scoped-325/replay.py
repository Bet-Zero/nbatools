"""Rebuild the December 3 fixed-cutoff package from previously reviewed originals."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import shutil
from contextlib import chdir
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from nbatools.commands.pipeline import (
    build_game_features,
    build_league_season_stats,
    build_schedule_context_features,
)
from nbatools.commands.pipeline.structured_participation import stage_structured_game
from nbatools.qualified_slices import RECEIPT, build_receipt, directory
from tools.readiness_refresh import git_blob

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "w9-current-281-20261129"
REVISED = PRIOR / "alternate-archive-20261205"
SEASON, KIND = "2026-27", "Regular Season"
SUFFIX = "2026-27_regular_season"
DATASETS = (
    "games",
    "schedule",
    "team_game_stats",
    "player_game_stats",
    "game_features",
    "player_game_features",
    "team_game_features",
    "league_season_stats",
    "schedule_context_features",
)
PINS = {
    "current281-originals.zip": "0ef43a75c63f17d0f36c753873da44bd39dc04f335efea990915aa88cf295a61",
    "current-286-auxiliary-and-beta.zip": (
        "8f10f4b564d3910313cddc081fcfbcc858dc0ee7591626284c03e1ec56b59141"
    ),
    "source-receipt.json": "e5ed193af590858e703d07ba54ef7cf06990c8a7fd13bfb4b433fb336d6fa39f",
}


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_pinned(path):
    raw = path.read_bytes()
    if digest(raw) != PINS[path.name]:
        raise ValueError(f"Retained source differs: {path.name}")
    return raw


def load_module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stage_participation(work, repo):
    prior = load_module(PRIOR / "replay.py")
    archive = PRIOR / "current281-originals.zip"
    read_pinned(archive)
    extracted = work / "evidence"
    index = prior.extract_checked(archive, PINS[archive.name], extracted)
    held = prior.checked_repo_archives(repo, index["held_repo_archives"])
    prior.stage_availability(extracted, index, held)
    delta = PRIOR / "current-286-auxiliary-and-beta.zip"
    read_pinned(delta)
    with ZipFile(delta) as files:
        names = ["current-286-phi-traditional.json", "current-286-phi-summary.json"]
        attempts = json.loads(files.read("source-cache-attempts.json"))
        pins = {record["path"]: record for record in attempts.values()}
        for name in names:
            (extracted / name).write_bytes(files.read(name))
        qual = json.loads(files.read("qualification.json"))
    direct_sources = {}
    retrieved = []

    for kind, name in zip(("boxscoretraditionalv3", "boxscoresummaryv3"), names, strict=True):
        key = f"nba_stats/json/{kind}/2027/0022600301.json"
        raw = (extracted / name).read_bytes()
        direct_sources[kind] = extracted / name
        pin = pins[key]
        if (
            git_blob(raw) != pin["blob"]
            or len(raw) != pin["bytes"]
            or pin["state"] != "completed"
            or pin["revision"] != qual["qualification"]["archive_revision"]
        ):
            raise ValueError("Retained 286-game original differs from its request receipt")
        retrieved.append(pin["started_at"])
    stage_structured_game(
        Path("data"),
        season=SEASON,
        season_type=KIND,
        game_id=22600301,
        traditional=direct_sources["boxscoretraditionalv3"],
        summary=direct_sources["boxscoresummaryv3"],
        summary_version=3,
        revision=qual["qualification"]["archive_revision"],
        retrieved_at=max(retrieved),
    )

    exact = json.loads(read_pinned(HERE / "source-receipt.json"))
    for entry in exact["sources"].values():
        raw = (HERE / entry["file"]).read_bytes()
        if (
            len(raw) != entry["bytes"]
            or digest(raw) != entry["sha256"]
            or git_blob(raw) != entry["git_blob_sha"]
        ):
            raise ValueError("Denver game source differs from the pinned mirror receipt")
    stage_structured_game(
        Path("data"),
        season=SEASON,
        season_type=KIND,
        game_id=22600328,
        traditional=HERE / exact["sources"]["boxscoretraditionalv3"]["file"],
        summary=HERE / exact["sources"]["boxscoresummaryv3"]["file"],
        summary_version=3,
        revision=exact["source_revision"],
        retrieved_at=max(row["completed_at"] for row in exact["sources"].values()),
    )


def build(work: Path, output: Path, repo: Path):
    work.mkdir(parents=True, exist_ok=False)
    originals = work / "originals"
    originals.mkdir()
    with ZipFile(REVISED / "incumbent-originals.zip") as archive:
        for name in ("incumbent-finder.json", "incumbent-players.json", "incumbent-schedule.json"):
            (originals / name).write_bytes(archive.read(name))
    validated = REVISED / "suggs-tov-correction.json"
    expected = json.loads(validated.read_bytes())
    correction = load_module(REVISED / "stage-turnover-correction.py")
    staging = work / "correction"
    actual = correction.stage(originals, staging, REVISED / "cross-archive-reconciliation.json")
    if actual != expected:
        raise ValueError("Corrected whole-game replay differs from independently reviewed evidence")
    shutil.copytree(staging / "after/data", work / "data")
    with chdir(work):
        stage_participation(work, repo)
        for builder in (
            build_game_features,
            build_schedule_context_features,
            build_league_season_stats,
        ):
            builder.run(SEASON, KIND)
    pin = json.loads((PRIOR / "core-reconciliation-20261205.json").read_bytes())
    source = pin["latest_core_sources"]["schedule"]
    receipt = build_receipt(
        work / "data",
        season=SEASON,
        kind=KIND,
        through="2026-12-03",
        observed_at=source["checked_at"],
        source_as_of=source["source_as_of"],
        source_schedule_sha256=source["sha256"],
        datasets=DATASETS,
    )
    (work / "data" / RECEIPT).write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted((work / "data").rglob("*")):
            if path.is_file():
                name = (directory(SEASON, KIND) / path.relative_to(work / "data")).as_posix()
                entry = ZipInfo(name)
                entry.compress_type = ZIP_DEFLATED
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, path.read_bytes(), compresslevel=9)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.work.resolve(), args.output.resolve(), Path.cwd().resolve())


if __name__ == "__main__":
    main()
