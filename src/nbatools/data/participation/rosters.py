"""Season roster attributes for every player who appeared, including departed players."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from nbatools.data.data_source import (
    PLAYER_NAMES_PATH,
    data_exists,
    data_generation_context,
    data_source_cache_key,
)
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.seasons import int_to_season
from nbatools.data.verified import inventory, read_csv, verify
from nbatools.deadlines import remaining_query_work
from nbatools.notes import Note

SEASON = "2026-27"
KIND = "Regular Season"
SUFFIX = "2026-27_regular_season"
SLICE = f"qualified_slices/{SUFFIX}"
RECEIPT = f"{SLICE}/receipt.json"
ROSTER = f"{SLICE}/raw/rosters/{SEASON}.csv"
BOXES = f"{SLICE}/raw/player_game_stats/{SUFFIX}.csv"
SERVICE = f"raw/player_service/{SEASON}.csv"
ROLES = f"raw/player_game_starter_roles/{SUFFIX}.csv"
ROLE_SOURCES = f"raw/player_role_sources/{SUFFIX}.json"
SOURCES = f"metadata/roster-sources/{SUFFIX}.json"
DIRECTORY_SOURCE = "raw/player_directory/playerindex-2027.json"
DIRECTORY_SHA256 = "3c29b4e4cb261868521f78da128e6529d1f7ff1c030bf8310a00ee3a48e1ec8c"
DIRECTORY_TABLE = "raw/player_directory/historical-v1.csv"
DIRECTORY_PROOF = "metadata/roster-sources/historical-v1.json"
HISTORICAL = tuple(int_to_season(year) for year in range(1996, 2026))


def directory_inputs(files):
    """The complete set of roster and appearance inputs for the closed seasons."""
    pins = {}
    for season in HISTORICAL:
        for name in (
            f"raw/rosters/{season}.csv",
            f"raw/player_game_stats/{season}_regular_season.csv",
            f"raw/player_game_stats/{season}_playoffs.csv",
            f"raw/player_season_advanced/{season}_regular_season.csv",
        ):
            pins[name] = files[name].sha256
    return hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest()


def _historical_directory() -> pd.DataFrame:
    """Verify this projection once per pinned generation, independently of today's slate."""
    proof = json.loads(verify(DIRECTORY_PROOF).read_bytes())
    files = inventory()
    if (
        proof["schema_version"] != 1
        or proof["source_sha256"] != DIRECTORY_SHA256
        or proof["inputs_sha256"] != directory_inputs(files)
        or proof["table_sha256"] != files[DIRECTORY_TABLE].sha256
    ):
        raise ValueError("Historical directory dependencies changed")
    verify(DIRECTORY_SOURCE, expected_sha256=DIRECTORY_SHA256)
    table = read_csv(DIRECTORY_TABLE, keep_default_na=False)
    if (
        table.empty
        or not table.season.isin(HISTORICAL).all()
        or table.duplicated(["season", "player_id"]).any()
        or not table.decision.isin(["", "rookie", "conflict"]).all()
        or not table.position.isin(["", "G", "F", "C", "G-F", "F-G", "C-F", "F-C"]).all()
    ):
        raise ValueError("Invalid historical directory rows")
    return table


def _apply_directory(traits, season, requested, notes):
    directory = FRAME_CACHE.get_or_load(
        ("historical-directory", data_source_cache_key()), _historical_directory
    )
    rows = directory.loc[directory.season.eq(season)].set_index("player_id")
    rows = rows.loc[rows.index.isin(traits.index)]
    if "position" in requested:
        positions = rows.position[rows.position.ne("")]
        if not positions.empty:
            if traits.loc[positions.index, "position"].notna().any():
                raise ValueError("Unexpected roster overlap with directory positions")
            traits.loc[positions.index, "position"] = positions
            notes.append(
                Note(
                    "directory_position",
                    "Missing positions use the NBA directory only in the last listed season.",
                )
            )
    if requested & {"rookie", "experience_years"}:
        conflicts = rows.index[rows.decision.eq("conflict")]
        if len(conflicts):
            traits.loc[conflicts, ["rookie", "experience_years"]] = pd.NA
            notes.append(
                Note(
                    "conflicting_service",
                    "Conflicting roster service and NBA first-season evidence are withheld.",
                )
            )
        rookies = rows.index[rows.decision.eq("rookie")]
        if "rookie" in requested and len(rookies):
            if traits.loc[rookies, "rookie"].notna().any():
                raise ValueError("Unexpected roster overlap with first-season evidence")
            traits.loc[rookies, "rookie"] = True
            notes.append(
                Note(
                    "rookie", "Rookie status also uses NBA first-season records and verified games."
                )
            )


def _matches_current(path: str) -> bool:
    """A subsequent daily switch may leave the old supplement stored but inactive."""
    if not data_exists(SOURCES):
        return False
    proof = json.loads(verify(SOURCES).read_bytes())
    pins = proof["dependencies"]
    if (
        proof["schema_version"] != 1
        or proof["season"] != SEASON
        or proof["season_type"] != KIND
        or set(pins) != {RECEIPT, ROSTER, BOXES, SERVICE, ROLES, ROLE_SOURCES}
        or not all(isinstance(pin, str) and len(pin) == 64 for pin in pins.values())
    ):
        raise ValueError("Mismatched roster evidence scope")
    if hashlib.sha256(verify(RECEIPT).read_bytes()).hexdigest() != pins[RECEIPT]:
        return False
    for name in (BOXES, ROSTER if path == SERVICE else ROLE_SOURCES, path):
        verify(name, expected_sha256=pins[name])
    return True


def require_role_evidence(season: str, kind: str) -> None:
    """Require the supplemental starter file to match the current official slate."""
    if (season, kind) == (SEASON, KIND) and not _matches_current(ROLES):
        raise ValueError("Matching starter evidence unavailable")


def _with_service(traits: pd.DataFrame, service: pd.DataFrame) -> pd.DataFrame:
    """Use official EXP across same-season teams without modifying game membership."""
    values = service.set_index("player_id").experience_years
    if (
        service.empty
        or not values.index.is_unique
        or not service.season.eq(SEASON).all()
        or not values.index.isin(traits.index).all()
        or not values.notna().all()
        or not (values.ge(0) & values.mod(1).eq(0)).all()
    ):
        raise ValueError("Invalid service-year identities or values")
    existing = traits.loc[values.index]
    if (
        existing.experience_years.astype("Int64").ne(values).fillna(False).any()
        or existing.rookie.isna().any()
        or existing.rookie.ne(values.eq(0)).any()
    ):
        raise ValueError("Service years conflict with season roster")
    return traits.assign(experience_years=traits.experience_years.fillna(values))


def _attributes(roster: pd.DataFrame, season: str) -> pd.DataFrame:
    """Use only attributes that agree across the player's stints in this season."""
    if (
        roster.empty
        or not roster.season.eq(season).all()
        or not roster.player_id.gt(0).all()
        or not roster.player_id.mod(1).eq(0).all()
        or roster.duplicated(["player_id", "team_id", "stint"]).any()
    ):
        raise ValueError("Invalid season roster identities")
    position = roster.position.astype("string").str.strip().str.upper()
    position = position.where(position.str.fullmatch(r"[GFC](?:-[GFC])?"))
    years = pd.to_numeric(
        roster.experience_years.astype("string").replace("R", "0"), errors="coerce"
    )
    years = years.where(years.ge(0) & years.mod(1).eq(0)).astype("Int64")
    rookie = years.eq(0)
    if "is_rookie" in roster:
        # A qualified current directory may certify veteran status for a
        # departed player whose exact official service time is unavailable.
        codes = pd.to_numeric(roster.is_rookie, errors="coerce")
        explicit = codes.where(codes.isin([0, 1])).astype("Int64").eq(1)
        conflict = (rookie != explicit).fillna(False)
        rookie = rookie.fillna(explicit).mask(conflict)
        years = years.mask(conflict)
    traits = pd.DataFrame(
        dict(player_id=roster.player_id, position=position, experience_years=years, rookie=rookie)
    )
    grouped = traits.groupby("player_id")
    return grouped.first().where(grouped.nunique().eq(1))


def _prior_summary(season: str) -> pd.DataFrame:
    """A positive official GP and minutes can rule out a subsequent rookie season."""
    year = int(season[:4])
    if season != int_to_season(year):
        raise ValueError("Invalid prior season")
    path = f"raw/player_season_advanced/{season}_regular_season.csv"
    if not data_exists(path):
        return pd.DataFrame(columns=["player_id"])
    frame = read_csv(
        path,
        usecols=[
            "season",
            "season_type",
            "as_of_date",
            "player_id",
            "games_played",
            "minutes_per_game",
        ],
    )
    as_of = pd.to_datetime(frame.as_of_date, errors="raise")
    if (
        not frame.season.eq(season).all()
        or not frame.season_type.eq("Regular Season").all()
        or not as_of.dt.year.between(year, year + 1).all()
        or as_of.nunique() != 1
        or frame.player_id.duplicated().any()
    ):
        raise ValueError("Mismatched prior season summary")
    positive = (
        frame.games_played.gt(0)
        & frame.games_played.mod(1).eq(0)
        & frame.minutes_per_game.gt(0)
        & np.isfinite(frame.minutes_per_game)
    )
    return frame.loc[positive, ["player_id"]]


def _prior_players(ids: set[int], season: str) -> set[int]:
    """Look up only needed prior seasons. A name alone cannot prove an appearance."""
    if not ids:
        return set()
    source = data_source_cache_key()
    index = FRAME_CACHE.get_or_load(
        ("roster-history", source),
        lambda: read_csv(PLAYER_NAMES_PATH.as_posix(), usecols=["player_id", "season"]),
    )
    candidates = index.loc[index.season.lt(season) & index.player_id.isin(ids)]
    found = set()
    for year, rows in candidates.sort_values("season", ascending=False).groupby(
        "season", sort=False
    ):
        remaining_query_work()
        remaining = set(rows.player_id) - found
        if not remaining:
            continue
        summary = FRAME_CACHE.get_or_load(
            ("roster-summary", source, year), lambda year=year: _prior_summary(year)
        )
        found.update(remaining.intersection(summary.player_id))
    return found


def attach_population(
    rows: pd.DataFrame, season: str, fields: set[str]
) -> tuple[pd.DataFrame, list[str]]:
    """Attach season attributes by ID, leaving game teams and all appearances intact."""
    requested = fields & {"rookie", "position", "experience_years"}
    if not requested:
        return rows, []
    if season != int_to_season(int(season[:4])) or not rows.season.eq(season).all():
        raise ValueError("Roster and game seasons differ")
    with data_generation_context():
        traits = _attributes(read_csv(f"raw/rosters/{season}.csv"), season)
        notes = [
            Note(
                "roster",
                "Player attributes use each season’s roster, including players who changed teams.",
            )
        ]
        if "experience_years" in requested and season == SEASON and _matches_current(SERVICE):
            traits = _with_service(traits, read_csv(SERVICE))
            notes.append(
                Note(
                    "prior_rosters",
                    "Service years include earlier official rosters from the same season.",
                )
            )
        traits = traits.reindex(pd.Index(rows.player_id.unique(), name="player_id"))
        if season in HISTORICAL and data_exists(DIRECTORY_PROOF):
            _apply_directory(traits, season, requested, notes)
        if requested & {"rookie", "experience_years"}:
            possible = traits.rookie.fillna("rookie" in requested)
            prior = _prior_players(set(traits.index[possible]), season)
            if prior:
                # Previous appearances prove a negative here. They cannot supply
                # an exact count of service years, a position or a roster date.
                conflict = traits.index.isin(prior) & traits.rookie.fillna(False)
                if conflict.any():
                    traits.loc[conflict, "experience_years"] = pd.NA
                    notes.append(
                        Note(
                            "appearance_conflict",
                            "Service years conflicting with prior appearances are withheld.",
                        )
                    )
                traits.loc[traits.index.isin(prior), "rookie"] = False
                if "rookie" in requested:
                    notes.append(
                        Note(
                            "prior_appearances",
                            "Prior NBA regular-season appearances also establish veteran status.",
                        )
                    )
        traits["rookie"] = traits.rookie.map({True: "yes", False: "no"}).astype("string")
        return rows.join(traits[sorted(requested)], on="player_id", validate="many_to_one"), notes
