"""Season team ratings retain all participants through ranking and set membership."""

import numpy as np
import pandas as pd

from nbatools.data.ratings import completed_ratings
from nbatools.data.seasons import int_to_season
from nbatools.deadlines import remaining_query_work
from nbatools.engine.study.table import Table, fixed_groups


def rating_table(stage, shape):
    frames = []
    dates = []
    for year in stage.years:
        remaining_query_work()
        frame, cutoff = completed_ratings(int_to_season(year), stage.season_type)
        frames.append(frame)
        dates.append(cutoff)
    rows = pd.concat(frames, ignore_index=True)
    keys = rows[["season", "team_id"]].rename(columns={"team_id": "team"})
    values = {k: rows[k].to_numpy(dtype=float, na_value=np.nan) for k in stage.measures}
    missing = {k: ~np.isfinite(v) for k, v in values.items()}
    exists = np.ones(len(rows), dtype=bool)
    table = Table(
        shape,
        fixed_groups(keys),
        values,
        missing,
        exists.copy(),
        exists.copy(),
        exists,
        meta={k: rows[k].to_numpy() for k in ("games_played", "wins", "losses", "as_of_date")},
        notes=[
            "NBA season ratings at source precision on the last final. "
            "Defensive rating is points allowed per 100 possessions. Lower is better."
        ],
    )
    # Historical abbreviations can change for the same franchise.
    table.meta["team_abbr"] = rows.team_abbr.to_numpy()
    table.rating_date = max(dates)
    absent = np.logical_or.reduce(list(missing.values()))
    if absent.any():
        table.note(
            f"{int(absent.sum())} team seasons have missing ratings. Their possible ranks are "
            f"retained."
        )
    return table, max(dates)
