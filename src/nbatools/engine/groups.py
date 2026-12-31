"""Bounded views over subject groups. Accumulate before materializing any game logs."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from nbatools.data.basketball import SERIES
from nbatools.data.ratings import RATINGS, possession_rate
from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import MissingGroup
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.summary import ADVANCED, SHOTS, WIN_CONTEXT, measurement
from nbatools.statistics.aggregate_metrics import METRIC_DESCRIPTORS
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS


@dataclass(frozen=True)
class Batch:
    """Position of every subject's matching rows in the same chronological order."""

    index: np.ndarray
    starts: np.ndarray
    lengths: np.ndarray
    width: int | None = None
    run_counts: np.ndarray | None = None

    @classmethod
    def grouped(cls, rows, keys):
        codes = rows.groupby(keys, observed=True, dropna=False).ngroup().to_numpy()
        order = np.argsort(codes, kind="stable")
        sizes = np.bincount(codes)
        return cls(order, sizes.cumsum() - sizes, sizes)

    def positions(self, i):
        start = self.starts[i]
        return self.index[start : start + self.lengths[i]]

    def reduce(self, values, operation=np.add):
        ordered = values[self.index]
        if self.width:
            windows = np.lib.stride_tricks.sliding_window_view(ordered, self.width)
            return operation.reduce(windows, axis=1)[self.starts]
        return operation.reduceat(ordered, self.starts)

    def outcomes(self, rows):
        """One verified team outcome per subject and game, even in a player split."""
        wins = self.reduce(rows.wl.eq("W").to_numpy(dtype=np.int64))
        return wins, self.lengths - wins

    def scores(self, request, rows):
        """A subject occurs at most once per game, so each group has unique games."""
        if self.run_counts is not None:
            return self.run_counts
        calc, metric = request.calculation, request.metric
        if calc == "distinct_players":
            return np.ones_like(self.lengths)
        if calc in {"count", "team_games", "distinct_games"}:
            return self.lengths
        if calc in ("high", "low"):
            values = rows[metric].to_numpy(dtype=float, na_value=np.nan)
            return self.reduce(values, np.fmax if calc == "high" else np.fmin)
        if metric in WIN_CONTEXT and calc == "average":
            values = rows[metric].to_numpy(dtype=np.longdouble, na_value=np.nan)
            return (self.reduce(values) / self.lengths).astype(float)
        if calc in {"wins", "losses", "record"} or metric == "win_pct":
            wins, losses = self.outcomes(rows)
            if calc == "wins":
                return wins
            if calc == "losses":
                return losses
            return wins / self.lengths
        if metric in RATINGS:
            columns = ("possessions", "opp_possessions", "pts", "opp_pts", "elapsed")
            totals = (self.reduce(rows[key].to_numpy(dtype=float)) for key in columns)
            return possession_rate(metric, *totals)[0]
        if metric in SHOTS:
            fields = METRIC_DESCRIPTORS[metric].required_columns
        elif metric in ADVANCED:
            fields = ADVANCED_INPUTS[metric]
        else:
            fields = [metric]
        totals = {k: self.reduce(rows[k].to_numpy(dtype=float, na_value=np.nan)) for k in fields}
        total, average, _, _ = measurement(metric, totals, self.lengths, None, None)
        return total if calc == "total" else average

    def order(self, request, rows):
        if request.rank:
            values = pd.Series(self.scores(request, rows))
            ascending = request.rank == "asc"
            order = values.sort_values(ascending=ascending, kind="stable").index.to_numpy()
            if self.width and not request.overlap:
                # All windows have the same width. Two can intersect only if
                # one contains an endpoint of the other. Avoid allocating and
                # reducing a new slice for every rejected stretch.
                occupied = bytearray(len(rows))
                taken = b"\x01" * self.width
                chosen = []
                for pos, idx in enumerate(order):
                    if pos % 1024 == 0:
                        remaining_query_work()
                    start = int(self.starts[idx])
                    stop = start + self.width
                    if not occupied[start] and not occupied[stop - 1]:
                        occupied[start:stop] = taken
                        chosen.append(idx)
                order = np.asarray(chosen, dtype=int)
                values = values.loc[order].reindex(values.index)
            ranked = values.rank(ascending=ascending, method="min").to_numpy()
            counts = np.bincount(np.nan_to_num(ranked).astype(int))
            return order, ranked, counts
        ids = request.player_ids if request.subject == "player" else request.team_ids
        order = np.arange(len(self.starts))
        if ids:
            first = rows[request.subject + "_id"].iloc[self.index[self.starts]]
            priority = first.map({identity: i for i, identity in enumerate(ids)})
            order = np.argsort(priority.to_numpy(), kind="stable")
        return order, None, None

    def covered(self, rows, order):
        """Unique games in eligible runs, counted once even if windows overlap."""
        marks = np.zeros(len(self.index) + 1, dtype=np.int32)
        start = self.starts[order]
        np.add.at(marks, start, 1)
        np.add.at(marks, start + self.lengths[order], -1)
        used = np.zeros(len(rows), dtype=bool)
        used[self.index] = marks[:-1].cumsum() > 0
        return rows if used.all() else rows[used]

    def select(self, request, rows, view, drill):
        remaining_query_work()
        if not len(self.starts):
            if drill is not None:
                raise MissingGroup("No such group")
            return 0, [], rows.iloc[:0], 0
        order, ranked, counts = self.order(request, rows)
        group_count = len(order)
        coverage = self.covered(rows, order) if request.sequence else rows
        remaining_query_work()
        population = group_count
        if request.include_ties:
            order = order[ranked[order] <= request.limit]
            group_count = len(order)
        elif request.calculation != "games":
            order = order[: request.limit]
        if drill is not None:
            if not 0 <= drill < len(order):
                raise MissingGroup("No such group")
            order = order[drill : drill + 1]
        elif view:
            order = order[view]
        elif len(order) > 5000:
            raise UnsupportedOperation("Choose a limit or page the result to inspect more groups.")
        entries = []
        for idx in order:
            remaining_query_work()
            rank, tied = None, 1
            if ranked is not None and pd.notna(ranked[idx]):
                rank = int(ranked[idx])
                tied = int(counts[rank])
            entries.append((idx, rank, tied))
        return group_count, entries, coverage, population


def can_batch(request, rows):
    """Permit additive, numeric and rate measures over unique subject games."""
    return (
        (
            request.subject in request.groups
            # Repeating the same score on both sides cannot change an
            # extreme. Rank game IDs before materializing the visible page.
            or (
                request.subject == "team"
                and request.groups == ("game",)
                and request.metric == "combined_pts"
                and request.calculation in {"high", "low"}
            )
        )
        and request.basis == "game"
        and (
            request.metric not in RATINGS
            or request.calculation not in {"average", "rate"}
            or ("possessions" in rows and rows.possessions.notna().all())
        )
        and request.calculation not in {*SERIES, "drought", "appearances"}
    )
