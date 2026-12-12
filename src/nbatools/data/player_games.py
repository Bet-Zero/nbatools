"""One season of player boxes with verified team outcomes and appearance evidence."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date

import pandas as pd

from nbatools.data.data_source import (
    LEGACY_GENERATION,
    DataSourceError,
    data_exists,
    data_generation_context,
    data_path,
    data_read_csv,
    data_read_text,
    data_source_cache_key,
    verified_generation_files,
)
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.freshness import manifest_entry
from nbatools.data.game_logs import score_margin_plus_minus
from nbatools.data.generation_manifest import MANIFEST_PATH, parse_generation_files
from nbatools.data.participation.observations import rounded_zero_participation
from nbatools.data.qualified_slices import served_paths
from nbatools.data.schemas import normalize_season_type
from nbatools.data.validation.source_invariants import validate_team_game_pair_invariants


class EvidenceUnavailable(Exception):
    """The requested sample cannot be established from the selected generation."""


@dataclass(frozen=True)
class PlayerSeason:
    generation: str
    cutoff: date
    rows: pd.DataFrame


def load_player_season(season: str, season_type: str) -> PlayerSeason:
    try:
        with data_generation_context() as generation:
            if generation == LEGACY_GENERATION:
                raise EvidenceUnavailable("Player games require an immutable generation")
            rows = FRAME_CACHE.get_or_load(
                ("player-season", data_source_cache_key(), season, season_type),
                lambda: _read_season(generation, season, season_type),
            )
            return PlayerSeason(generation, rows.game_date.max().date(), rows.copy())
    except (DataSourceError, OSError, KeyError, TypeError, ValueError) as exc:
        raise EvidenceUnavailable(
            f"Invalid or missing {season} {season_type} boxes: {exc}"
        ) from exc


def _read_season(generation: str, season: str, season_type: str) -> pd.DataFrame:
    entry = manifest_entry(season, season_type)
    if not entry or not entry["raw_complete"]:
        raise EvidenceUnavailable(f"No complete raw coverage for {season} {season_type}")

    # Local restores, including historical partitions with only a completion flag,
    # must still match the selected generation's inventory.
    inventory = verified_generation_files()
    if inventory is None:
        inventory = parse_generation_files(json.loads(data_read_text(MANIFEST_PATH)), generation)
    paths = served_paths()
    suffix = f"{season}_{normalize_season_type(season_type)}"

    def verify(path: str) -> None:
        record = inventory[paths.get(path, path)]
        with data_path(path).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != record.sha256:
                raise EvidenceUnavailable(f"Generation checksum mismatch for {path}")

    def read(dataset: str) -> pd.DataFrame:
        path = f"raw/{dataset}/{suffix}.csv"
        verify(path)
        rows = data_read_csv(path, dtype={"game_id": str})
        rows["game_date"] = pd.to_datetime(rows["game_date"])
        if (
            rows.empty
            or not rows["season"].eq(season).all()
            or not rows["season_type"].eq(season_type).all()
            or not rows["game_id"].str.fullmatch(r"[0-9]{1,10}", na=False).all()
            or rows.game_date.isna().any()
        ):
            raise EvidenceUnavailable(f"Invalid scope or game identity in {dataset}")
        rows["game_id"] = rows.game_id.str.zfill(10)
        return rows

    if entry["validation_state"] == "legacy_unverified":
        verify("metadata/backfill_manifest.csv")
    for extra in (
        f"raw/player_game_availability/{suffix}.csv",
        f"raw/player_game_inactive/{suffix}.csv",
        f"raw/player_game_inactive/{suffix}.source.json",
    ):
        if data_exists(extra):
            verify(extra)
    rows = _join_boxes(read("games"), read("team_game_stats"), read("player_game_stats"))
    zero = rows.minutes.eq(0)
    rows["participation"] = "played"
    if zero.any():
        listed = rows.loc[zero].assign(game_id=rows.loc[zero, "game_id"].astype(int))
        rows.loc[zero, "participation"] = rounded_zero_participation(listed, [season], season_type)
    return rows


def _join_boxes(games: pd.DataFrame, teams: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    if not games["is_final"].eq(1).all():
        raise EvidenceUnavailable("Expected completed games")
    validate_team_game_pair_invariants(score_margin_plus_minus(teams), games=games)
    dates = games.set_index("game_id").game_date
    if not teams.game_date.eq(teams.game_id.map(dates)).all():
        raise EvidenceUnavailable("Team dates disagree with finals")
    if (
        players.duplicated(["game_id", "player_id"]).any()
        or not players["player_id"].gt(0).all()
        or not players.player_id.mod(1).eq(0).all()
        or players["player_name"].isna().any()
        or not players["minutes"].ge(0).all()
        or not players["pts"].ge(0).all()
    ):
        raise EvidenceUnavailable("Incomplete or duplicate player boxes")

    for stat in ("pts", "reb", "ast"):
        values = players[stat].dropna()
        if not (values.ge(0) & values.mod(1).eq(0)).all():
            raise EvidenceUnavailable(f"Invalid player {stat} counts")

    keys = ["game_id", "team_id"]
    totals = players.groupby(keys).pts.sum()
    scores = teams.set_index(keys).pts
    if not totals.reindex(scores.index).eq(scores).all():
        raise EvidenceUnavailable("Player points do not reconcile with final scores")

    # Take outcome and venue only from the paired team rows. Require the same
    # matchup and date even when the two numeric join keys match.
    identity = [*keys, "game_date", "opponent_team_id"]
    rows = players[[*identity, "player_id", "player_name", "minutes", "pts", "reb", "ast"]].merge(
        teams[
            [
                *identity,
                "wl",
                "is_home",
                "is_away",
                *[k for k in ("team_abbr", "opponent_team_abbr") if k in teams],
            ]
        ],
        on=identity,
        how="left",
        validate="many_to_one",
    )
    if not rows.wl.isin(["W", "L"]).all():
        raise EvidenceUnavailable("Missing player team outcome")
    rows["venue"] = "neutral"
    rows.loc[rows.is_home.eq(1), "venue"] = "home"
    rows.loc[rows.is_away.eq(1), "venue"] = "away"
    return rows
