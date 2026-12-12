"""Bounded views over subject groups. Accumulate before materializing any game logs."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from nbatools.data.basketball import SERIES
from nbatools.data.ratings import RATINGS
from nbatools.deadlines import remaining_query_work
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.summary import ADVANCED, SHOTS, measurement
from nbatools.statistics.aggregate_metrics import METRIC_DESCRIPTORS
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS


@dataclass(frozen=True)
class Batch:
    """Position of every subject's matching rows in the same chronological order."""

    index: np.ndarray
    starts: np.ndarray
    lengths: np.ndarray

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
        return operation.reduceat(values[self.index], self.starts)

    def scores(self, request, rows):
        """A subject occurs at most once per game, so each group has unique games."""
        calc, metric = request.calculation, request.metric
        if calc == "distinct_players":
            return np.ones_like(self.lengths)
        if calc in {"count", "team_games", "distinct_games"}:
            return self.lengths
        if calc in ("high", "low"):
            values = rows[metric].to_numpy(dtype=float, na_value=np.nan)
            return self.reduce(values, np.fmax if calc == "high" else np.fmin)
        if calc in {"wins", "losses", "record"} or metric == "win_pct":
            wins = self.reduce(rows.wl.eq("W").to_numpy(dtype=np.int64))
            if calc == "wins":
                return wins
            if calc == "losses":
                return self.lengths - wins
            return wins / self.lengths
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

    def select(self, request, rows, view, drill):
        remaining_query_work()
        order, ranked, counts = self.order(request, rows)
        remaining_query_work()
        if request.calculation != "games":
            order = order[: request.limit]
        if drill is not None:
            if not 0 <= drill < len(order):
                raise IndexError("No such group")
            order = order[drill : drill + 1]
        elif view:
            order = order[view]
        elif len(order) > 5000:
            raise UnsupportedOperation("Choose a limit or page the result to inspect more groups.")
        for idx in order:
            remaining_query_work()
            rank, tied = None, 1
            if ranked is not None and pd.notna(ranked[idx]):
                rank = int(ranked[idx])
                tied = int(counts[rank])
            yield rows.iloc[self.positions(idx)], rank, tied


def can_batch(request):
    """Permit additive, numeric and rate measures over unique subject games."""
    return (
        request.subject in request.groups
        and request.basis == "game"
        and not request.sequence
        and request.metric not in RATINGS
        and request.calculation not in {*SERIES, "drought", "appearances"}
    )
