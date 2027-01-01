"""Season ratings for the team field or specific players on verified full samples."""

import numpy as np
import pandas as pd

from nbatools.data.clubs import club
from nbatools.data.ratings import completed_player_ratings, completed_ratings
from nbatools.data.seasons import int_to_season
from nbatools.deadlines import remaining_query_work
from nbatools.engine.study.table import Table, fixed_groups, team_labels
from nbatools.notes import Note


def rating_table(stage, shape):
    frames = []
    dates = []
    for year in stage.years:
        remaining_query_work()
        season = int_to_season(year)
        if stage.player_ids:
            frame, cutoff = completed_player_ratings(season, stage.season_type, stage.player_ids)
        else:
            frame, cutoff = completed_ratings(season, stage.season_type)
        frames.append(frame)
        dates.append(cutoff)
    rows = pd.concat(frames, ignore_index=True)
    if stage.player_ids:
        subject = "player"
        labels = dict(zip(rows.player_id, rows.player_name, strict=True))
        meta = ("games_played", "as_of_date")
        scope = "Player ratings cover team possessions while that player was on the floor. "
    else:
        subject = "team"
        labels = team_labels(rows, "team_id", "team_abbr", {"season": "season"})
        meta = ("games_played", "wins", "losses", "as_of_date")
        scope = ""
    key = subject + "_id"
    keys = rows[["season", key]].rename(columns={key: subject})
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
        labels={subject: labels},
        clubs=tuple(rows.club)
        if "club" in rows
        else tuple(club(x.team_id, x.team_abbr, x.season, x.season) for x in rows.itertuples())
        if subject == "team"
        else (),
        meta={k: rows[k].to_numpy() for k in meta},
        notes=[
            Note(
                "season_ratings",
                f"NBA season ratings at source precision on the last final. {scope}"
                "Defensive rating is points allowed per 100 possessions. Lower is better.",
            )
        ],
    )
    table.rating_date = max(dates)
    absent = np.logical_or.reduce(list(missing.values()))
    if absent.any():
        table.note(
            Note(
                "missing_ratings",
                f"{int(absent.sum())} {subject} seasons have missing ratings. "
                "Their possible ranks are "
                f"retained.",
                count=int(absent.sum()),
            )
        )
    return table, max(dates)
