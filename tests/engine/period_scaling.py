"""Read-only, separate-process check of period expansion. See docs/development.md."""

import hashlib
import json
import resource
import sys
import time
from dataclasses import replace
from unittest.mock import patch

import pandas as pd

from nbatools.data import period_samples
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.verified import verify
from nbatools.engine import player_games
from nbatools.engine.page import Page, answer
from nbatools.engine.selection import UnsupportedOperation


def request(copies=2, period="quarters", floor=120):
    by = ["player", "period", "role"]
    year = 2026 - copies
    return dict(
        version="2",
        stages=[
            dict(
                kind="games",
                name="quarters",
                season=f"{year}-{(year + 1) % 100:02}",
                end_season="2025-26",
                season_type="Regular Season",
                period=period,
                by=by,
                measures=["total_pts", "fg_pct", "total_fga", "avg_reb", "efg_pct"],
                minimums=[dict(by=by, stat="fga", minimum=floor)],
                rank=dict(column="efg_pct", order="desc", within=["period", "role"], top=5),
            )
        ],
    )


def shifted(rows, season):
    # Change both dates and IDs to keep synthetic copies disjoint. No writes.
    offset = int(season[:4]) - 2025
    games = rows.game_id.astype("int64") + offset * 100_000
    dates = rows.game_date.astype("datetime64[ns]") + pd.Timedelta(days=offset * 365)
    return rows.assign(game_id=games.astype(str).str.zfill(10), game_date=dates)


def scale(n):
    # Substitute the verified 2025-26 season only at the input boundary.
    # Run validation, aggregation, qualification and ranking as usual.
    load, attach = player_games.load_player_season, player_games.attach

    def season_box(season, kind):
        return replace(load("2025-26", kind), generation="synthetic-scaling")

    def full_games(rows, season, kind, *args, **kwargs):
        frame, notes = attach(rows, "2025-26", kind, *args, **kwargs)
        return shifted(frame, season).assign(season=season), notes

    def periods(season, kind, player):
        subject = "player" if player else "team"
        path = verify(f"raw/{subject}_game_period_stats/2025-26_regular_season.csv")
        return FRAME_CACHE.get_or_load(
            ("synthetic", season, player, str(path)),
            lambda: shifted(period_samples._compact_input(path, "2025-26", kind, player), season),
        )

    with (
        patch.object(player_games, "load_player_season", season_box),
        patch.object(player_games, "attach", full_games),
        patch.object(period_samples, "_read", periods),
    ):
        try:
            data = answer(Page(request=request(n, floor=120 * n), page_size=50))
        except UnsupportedOperation as exc:
            if n != 4 or "300,000 period records" not in str(exc):
                raise
            return str(exc)
    assert n < 4 and data["complete"] and data["group_count"] == len(data["rows"]) == 40
    # Compare the same complete leaderboard across copies. Only totals, rate
    # inputs and dates should change with the number of duplicate seasons.
    normalized = []
    for row in data["rows"]:
        values = {
            k: v / n if k in {"games", "total_pts", "total_fga"} else v
            for k, v in row["values"].items()
            if k not in {"first_date", "last_date"}
        }
        inputs = {k: [x / n for x in v] for k, v in row["rate_inputs"].items()}
        normalized.append(
            {k: row[k] for k in ["keys", "rank", "tied", "evidence", "missing"]}
            | dict(values=values, rate_inputs=inputs)
        )
    return hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"quarters", "halves", "1", "2", "3", "4"}:
        raise SystemExit("Pass quarters or halves for a real request, or 1–4 for synthetic copies.")
    if sys.argv[1] in {"quarters", "halves"}:
        print(json.dumps(request(period=sys.argv[1])))
    else:
        start = time.monotonic()
        result = scale(int(sys.argv[1]))
        print(
            "Synthetic copies",
            sys.argv[1],
            result,
            round(time.monotonic() - start, 3),
            "seconds",
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "peak RSS (KiB on Linux)",
        )
