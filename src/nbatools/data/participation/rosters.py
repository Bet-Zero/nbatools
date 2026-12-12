"""Season roster attributes for every player who appeared, including departed players."""

from __future__ import annotations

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
from nbatools.data.verified import read_csv
from nbatools.deadlines import remaining_query_work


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
        traits = traits.reindex(pd.Index(rows.player_id.unique(), name="player_id"))
        notes = ["Player attributes use each season’s roster, including players who changed teams."]
        if requested & {"rookie", "experience_years"}:
            possible = traits.rookie.fillna("rookie" in requested)
            prior = _prior_players(set(traits.index[possible]), season)
            if prior:
                # Previous appearances prove a negative here. They cannot supply
                # an exact count of service years, a position or a roster date.
                conflict = traits.index.isin(prior) & traits.rookie.fillna(False)
                if conflict.any():
                    traits.loc[conflict, "experience_years"] = pd.NA
                    notes.append("Service years conflicting with prior appearances are withheld.")
                traits.loc[traits.index.isin(prior), "rookie"] = False
                if "rookie" in requested:
                    notes.append(
                        "Prior NBA regular-season appearances also establish veteran status."
                    )
        traits["rookie"] = traits.rookie.map({True: "yes", False: "no"}).astype("string")
        return rows.join(traits[sorted(requested)], on="player_id", validate="many_to_one"), notes
