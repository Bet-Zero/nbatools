"""Qualify historical NBA directory evidence in a new local generation.

Use --base GENERATION_DIR --manifest-sha256 SHA --work NEW_DIR --capture
INPUTS/context/playerindex-2027.json. Reuses the retained historical PlayerIndex.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import pandas as pd

from nbatools.data.generation_manifest import MANIFEST_PATH, parse_generation_files
from nbatools.data.participation.rosters import (
    DIRECTORY_PROOF,
    DIRECTORY_SHA256,
    DIRECTORY_SOURCE,
    DIRECTORY_TABLE,
    HISTORICAL,
    _attributes,
    directory_inputs,
)
from nbatools.pipeline.structured_participation import _table
from tools.cloud_nba_archive import MIRROR
from tools.qualify_optional import REVISION, digest, qualify_layer, write

BASE_SHA256 = "32f9a33d1912e0b261ae92d2dfcc3552ce76824b2998e32ac768a9f2ff318cbf"


def player_index(document):
    params = document["parameters"]
    if (
        document["resource"] != "playerindex"
        or params["Season"] != "2026-27"
        or params["LeagueID"] != "00"
        or params["Historical"] != 1
        or params["TeamID"] != 0
        or params["Active"] != 0
    ):
        raise ValueError("Invalid directory scope")
    frame = _table(document, "PlayerIndex")
    first, last = frame.FROM_YEAR.astype(int), frame.TO_YEAR.astype(int)
    if not (
        frame.PERSON_ID.is_unique
        and frame.PERSON_ID.gt(0).all()
        and frame.PERSON_ID.mod(1).eq(0).all()
        and (first.ge(1946) & first.le(last) & last.le(2026)).all()
        and frame.POSITION.dropna().isin(["G", "F", "C", "G-F", "F-G", "F-C", "C-F"]).all()
    ):
        raise ValueError("Invalid directory identity, year or position")
    return {
        row.PERSON_ID: (int(row.FROM_YEAR), int(row.TO_YEAR), row.POSITION)
        for row in frame.itertuples()
    }


def observations(season, index, traits, appearances, positive, prior, counts):
    """Do not project a career team, a starting role or a count of service years."""
    year = int(season[:4])
    for pid in sorted(appearances.keys() & index.keys()):
        first, last, listed = index[pid]
        if not first <= year <= last:
            raise ValueError("An appearance lies outside the directory years")
        position = decision = ""
        if year == last and pd.notna(listed) and listed:
            if pid in traits.index:
                if pd.isna(traits.at[pid, "position"]) or traits.at[pid, "position"] != listed:
                    raise ValueError("Last-season position conflicts with roster")
                counts["confirmed_positions"] += 1
            else:
                position = listed
                counts["added_positions"] += 1
                counts["position_rows"] += appearances[pid]
        if year == first and pid in positive and pid not in prior:
            if pid not in traits.index:
                decision = "rookie"
                counts["added_rookies"] += 1
                counts["rookie_rows"] += appearances[pid]
            elif pd.notna(service := traits.at[pid, "experience_years"]):
                if service > 0:
                    decision = "conflict"
                    counts["conflicts"] += 1
                else:
                    counts["confirmed_rookies"] += 1
        if position or decision:
            yield (season, pid, position, decision)


def _read(stage, season, category, scope, fields):
    label = "Regular Season" if scope == "regular_season" else "Playoffs"
    path = stage / "raw" / category / f"{season}_{scope}.csv"
    rows = pd.read_csv(path, usecols=["season", "season_type", "player_id", *fields])
    if (
        rows.empty
        or not rows.season.eq(season).all()
        or not rows.season_type.eq(label).all()
        or not rows.player_id.gt(0).all()
        or rows.duplicated(["player_id", *(["game_id"] if "game_id" in fields else [])]).any()
    ):
        raise ValueError("Invalid player-season evidence")
    return rows


def stage_inputs(stage, capture):
    manifest = json.loads((stage / MANIFEST_PATH).read_bytes())
    files = parse_generation_files(manifest, manifest["generation_id"])
    evidence = json.loads((stage / "metadata/context-sources.json").read_bytes())
    if (
        evidence["repository"] != MIRROR
        or evidence["revision"] != REVISION
        or evidence["files"]["playerindex/2027.json"] != DIRECTORY_SHA256
        or capture.is_symlink()
        or digest(capture) != DIRECTORY_SHA256
    ):
        raise ValueError("Changed historical PlayerIndex source")
    original = capture.read_bytes()
    index = player_index(json.loads(original))
    counts, prior, supplements = Counter(), set(), []
    for season in HISTORICAL:
        traits = _attributes(pd.read_csv(stage / f"raw/rosters/{season}.csv"), season)
        games = _read(stage, season, "player_game_stats", "regular_season", ["game_id"])
        playoffs = _read(stage, season, "player_game_stats", "playoffs", ["game_id"])
        summary = _read(
            stage,
            season,
            "player_season_advanced",
            "regular_season",
            ["games_played", "minutes_per_game"],
        )
        played = summary.games_played.gt(0) & summary.minutes_per_game.gt(0)
        positive = set(summary.loc[played, "player_id"]) & set(games.player_id)
        appearances = Counter(games.player_id) + Counter(playoffs.player_id)
        supplements.extend(
            observations(season, index, traits, appearances, positive, prior, counts)
        )
        # Any earlier listing blocks a debut inference, even a rounded-zero clock.
        prior.update(appearances)
        prior.update(summary.loc[summary.games_played.gt(0), "player_id"])
    if counts != {
        "added_positions": 854,
        "confirmed_positions": 1472,
        "position_rows": 10646,
        "added_rookies": 352,
        "confirmed_rookies": 2050,
        "rookie_rows": 3353,
        "conflicts": 2,
    }:
        raise ValueError(f"Historical evidence coverage changed: {dict(counts)}")
    table = pd.DataFrame(supplements, columns=["season", "player_id", "position", "decision"])
    write(stage, DIRECTORY_SOURCE, original)
    write(stage, DIRECTORY_TABLE, table.to_csv(index=False).encode())
    proof = dict(
        schema_version=1,
        repository=MIRROR,
        revision=REVISION,
        source="nba_stats/json/playerindex/2027.json",
        attribution="NBA Stats via SportsDataverse (CC BY 4.0)",
        source_sha256=DIRECTORY_SHA256,
        inputs_sha256=directory_inputs(files),
        table_sha256=digest(stage / DIRECTORY_TABLE),
        scope=(
            "PlayerIndex POSITION only in TO_YEAR. FROM_YEAR with positive regular-season "
            "GP and MPG, a matching game log and no earlier listing supports rookie status. "
            "Positive EXP conflicts are withheld. No team or service-year projection."
        ),
        counts=counts,
    )
    write(stage, DIRECTORY_PROOF, json.dumps(proof, sort_keys=True, indent=2).encode())
    return proof


def qualify(base: Path, manifest_sha256: str, work: Path, capture: Path):
    if manifest_sha256 != BASE_SHA256:
        raise ValueError("Pinned indexed predecessor required")
    return qualify_layer(
        base, manifest_sha256, work, "directory", lambda stage: stage_inputs(stage, capture)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("base", "work", "capture"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))
