"""Optional statistical evidence in the selected immutable generation.

Read only the subjects and grains supported by each capture. A blank network
on a verified schedule differs from an unknown broadcast on a legacy file.
"""

from __future__ import annotations

import pandas as pd

from nbatools.data.data_source import data_generation_context
from nbatools.data.qualified_slices import served_slices
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import read_csv
from nbatools.pipeline.official_schedule import official_final_rows


def _channels(games: pd.DataFrame, schedule: pd.DataFrame, source_sha: str) -> pd.Series:
    final = official_final_rows(schedule)
    if (
        final is None
        or "national_tv" not in final
        or not final.schedule_source_sha256.eq(source_sha).all()
        or not final.national_tv.fillna("").str.strip().ne("").any()
    ):
        raise ValueError("No verified national broadcast schedule")
    final.index = final.game_id.astype(str).str.zfill(10)
    matches = final.reindex(games.game_id)
    matches.index = games.index
    if (
        not (
            matches.season.eq(games.season)
            & matches.season_type.eq(games.season_type)
            & pd.to_datetime(matches.game_date).eq(pd.to_datetime(games.game_date))
            & (
                (matches.team_a_id.eq(games.team_id) & matches.team_b_id.eq(games.opponent_team_id))
                | (
                    matches.team_b_id.eq(games.team_id)
                    & matches.team_a_id.eq(games.opponent_team_id)
                )
            )
        )
        .fillna(False)
        .all()
    ):
        raise ValueError("Broadcast evidence does not match the requested games")
    return matches.national_tv.astype("string").fillna("").str.strip()


@data_generation_context()
def national_tv(games: pd.DataFrame) -> pd.Series:
    """Network list per game, empty for no listing and NA for missing evidence."""
    result = pd.Series(pd.NA, index=games.index, dtype="string")
    slices = served_slices()
    for (season, kind), group in games.groupby(["season", "season_type"]):
        receipt = slices.get((season, kind))
        if not receipt:
            continue
        suffix = f"{season}_{normalize_season_type(kind)}.csv"
        schedule = read_csv(f"raw/schedule/{suffix}", dtype={"game_id": str})
        result.loc[group.index] = _channels(group, schedule, receipt["source_schedule_sha256"])
    return result
