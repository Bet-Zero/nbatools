"""Apply an independently qualified clock supplement after loading closed-season boxes."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from nbatools.data.data_source import data_exists, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.verified import inventory, read_csv, verify

PROOF = "metadata/historical_clocks.json"
TABLE = "raw/historical_clocks.csv"
SOURCES = "raw/historical_clock_sources"
PROOF_SHA256 = "f0d5a068593af4d24921745015dc869fff452f9547597b06e86d004096f05afe"
SCOPES = (
    ("1996-97", "Regular Season"),
    ("2004-05", "Regular Season"),
    ("2005-06", "Regular Season"),
    ("2005-06", "Playoffs"),
    ("2006-07", "Regular Season"),
)
KEYS = ["game_id", "game_date", "team_id", "player_id"]
# Closed input inventory. Qualification independently derives the set from all
# historical boxes without verified durations and refuses any scope change.
GAME_IDS = tuple(
    """
    0020400396 0020500347 0020500392 0020500414 0020500441 0020500522 0020500726 0020500748
    0020500976 0020501089 0020501143 0020501177 0020501203 0020600020 0020600036 0020600060
    0020600111 0020600120 0020600190 0020600191 0020600193 0020600211 0020600225 0020600226
    0020600255 0020600284 0020600289 0020600297 0020600314 0020600322 0020600330 0020600331
    0020600344 0020600358 0020600405 0020600415 0020600417 0020600445 0029600070 0040500113
    """.split()
)


def _supplement() -> pd.DataFrame:
    # The pinned receipt binds the complete source list, closed-season inputs
    # and derived table. Avoid loading a game archive on every statistics query.
    proof = json.loads(verify(PROOF, expected_sha256=PROOF_SHA256).read_bytes())
    files = inventory()
    if any(files[k].sha256 != sha for k, sha in proof["dependencies"].items()):
        raise ValueError("Historical clock dependencies changed")
    frame = read_csv(TABLE, dtype={"game_id": str}, parse_dates=["game_date"])
    if frame.duplicated(KEYS).any():
        raise ValueError("Duplicate historical player clock")
    return frame.set_index(KEYS)


def apply_historical_clocks(
    rows: pd.DataFrame, season: str, season_type: str
) -> tuple[pd.DataFrame, str | None]:
    """Keep original reported minutes and box counts. Never estimate disputed times."""
    if (season, season_type) not in SCOPES:
        return rows, None
    affected = rows.game_id.isin(GAME_IDS)
    if not affected.any():
        return rows, None
    selected = rows.loc[affected, KEYS]
    # Older generations still have the impossible totals. Withhold those clocks
    # even when the matching supplement is unavailable.
    notes = []
    result = rows.copy(deep=False)
    result["side_disputed"] = False
    if data_exists(PROOF):
        evidence = FRAME_CACHE.get_or_load(
            ("historical-clocks", data_source_cache_key()), _supplement
        )
        matched = selected.join(evidence, on=KEYS, validate="one_to_one")
        if not (
            matched.season.eq(season).all()
            and matched.season_type.eq(season_type).all()
            and matched.decision.notna().all()
        ):
            raise ValueError("Historical clocks do not match listed players")
        known = matched.decision.eq("verified")
        if known.any():
            notes.append("Reconciled NBA traditional boxes supply corrected times to the second.")
        disputed = matched.decision.isin(["side_conflict", "comment_conflict"])
        state = rows.participation.copy()
        state.loc[matched.index[known]] = "played"
        state.loc[matched.index[disputed]] = "unknown"
        result["participation"] = state
        result.loc[matched.index[matched.decision.eq("side_conflict")], "side_disputed"] = True
        player = matched.player_seconds / 60
        team = matched.team_seconds / 60
    else:
        player = team = pd.Series(np.nan, index=selected.index)
    if player.isna().any():
        notes.append("Unreconciled NBA game clocks and disputed appearances remain unknown.")
    for key, clock in (
        ("minutes", player),
        ("exact_minutes", player),
        ("team_minutes", team),
        ("opp_minutes", team),
    ):
        values = rows[key].astype(float)
        values.loc[selected.index] = clock
        result[key] = values
    result["minutes_resolution"] = rows.minutes_resolution.mask(affected, 1 / 60)
    return result, " ".join(notes)
