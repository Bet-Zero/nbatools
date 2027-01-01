"""Unpaged tables retain values in each possible resolution of their sample.

The first n entries are the verified preview. Keep existence, the value of
each column, eligibility, rank and top membership as separate claims.
"""

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from nbatools.data.clubs import Club
from nbatools.deadlines import remaining_query_work
from nbatools.engine.ranking import RankBounds, missing_score_bound, possible_ranks, rank_scope
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study import choices, intervals
from nbatools.engine.study.schema import Shape
from nbatools.engine.uncertainty import Samples
from nbatools.notes import Note


def guard(count, limit, what):
    if count > limit:
        raise UnsupportedOperation(
            f"Too many {what} ({limit:,} maximum). Choose fewer seasons, players or windows."
        )


@dataclass
class Table:
    shape: Shape
    samples: Samples
    values: dict[str, np.ndarray]
    missing: dict[str, np.ndarray]
    may: np.ndarray
    must: np.ndarray
    visible: np.ndarray
    labels: dict[str, dict] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    excluded: dict[str, int] = field(default_factory=dict)
    # Shallow edges into earlier stage rows. The full game logs only need
    # to be kept on inspection requests.
    parents: dict = field(default_factory=dict)
    parent_cases: dict[str, np.ndarray] = field(default_factory=dict)
    records: object | None = None
    meta: dict = field(default_factory=dict)
    clubs: tuple[Club | None, ...] = ()
    fixtures: pd.DataFrame | None = None
    open_keys: bool = False
    omitted: dict[str, dict[int, str]] = field(default_factory=dict)
    open_ranks: bool = False
    rating_date: date | None = None
    roster_dates: pd.Series | None = None
    order: np.ndarray | None = None
    rank: np.ndarray | None = None
    peer_count: np.ndarray | None = None
    ties: np.ndarray | None = None
    bounds: RankBounds | None = None
    bounded_peers: np.ndarray | None = None
    eligible: np.ndarray | None = None
    assured: np.ndarray | None = None
    possible: np.ndarray | None = None
    changes: dict = field(default_factory=dict)
    coverage: dict = field(default_factory=dict)
    ratios: dict = field(default_factory=dict)
    upper: dict[str, intervals.Upper] = field(default_factory=dict)
    # A later fraction may reuse one of the inputs to a bounded denominator.
    sums: dict[str, tuple] = field(default_factory=dict)
    shared: dict[str, tuple[str, ...]] = field(default_factory=dict)
    translations: dict[str, tuple[str, str]] = field(default_factory=dict)

    @property
    def keys(self):
        return self.samples.keys

    @property
    def detail(self):
        """Only observed cells feed downstream steps. Presentation rows never add facts."""
        return ~(
            self.meta.get("empty", np.zeros(len(self.keys), dtype=bool))
            | self.meta.get("subtotal", False)
        )

    def club(self, i):
        # A generated empty cell, unseen parent, or open selection
        # cannot name the club of the sample.
        return None if self.open_keys or i >= len(self.clubs) else self.clubs[i]

    def note(self, message):
        if message not in self.notes:
            self.notes.append(message)


def team_labels(rows, key, label, periods):
    """An ID can span several cities. Keep the names at each requested period."""
    pairs = rows[[key, label]].dropna().drop_duplicates()
    result = dict(pairs.itertuples(index=False, name=None))
    if len(result) == len(pairs):
        return result
    changed = pairs[key].duplicated(keep=False)
    ids = pairs.loc[changed, key]
    for club, entries in pairs[changed].groupby(key, observed=True):
        result[club] = " / ".join(sorted(entries[label]))
    for name, column in periods.items():
        facts = rows.loc[rows[key].isin(ids), [key, column, label]].drop_duplicates()
        for club, period, group in (
            facts.groupby([key, column], observed=True)
            .agg({label: "unique"})
            .reset_index()
            .itertuples(index=False, name=None)
        ):
            result[club, name, period] = " / ".join(sorted(group))
    return result


def fixed_groups(keys):
    n = len(keys)
    return Samples(keys, np.arange(n), np.ones(n, dtype=int), {}, [])


def _operand(table, arg):
    if isinstance(arg, str):
        return table.values[arg], table.missing[arg]
    return np.full(len(table.may), arg, dtype=float), np.zeros_like(table.may)


def _test(table, test):
    a, m = _operand(table, test.column)
    b, n = _operand(table, test.value)
    # An undefined ratio fails both a comparison and its inverse. A genuinely
    # missing input can change the outcome unless the other side is undefined.
    undefined = (np.isnan(a) & ~m) | (np.isnan(b) & ~n)
    passed, variable = intervals.compare(table, test, a, b)
    unknown = ((m & ~np.isfinite(a)) | (n & ~np.isfinite(b)) | variable) & ~undefined
    return ~undefined & ~unknown & passed, unknown


def _formula(table, f):
    if f.op == "count_if":
        total = np.zeros(len(table.may))
        missing = np.zeros_like(table.may)
        for test in f.tests:
            passed, unknown = _test(table, test)
            total += passed
            missing |= unknown
        total[missing] = np.nan
        return total, missing
    a, m = _operand(table, f.args[0])
    b, n = _operand(table, f.args[1])
    undefined = (np.isnan(a) & ~m) | (np.isnan(b) & ~n)
    try:
        out, zero = intervals.calculate(table, f, a, b)
        undefined |= zero
    except OverflowError as exc:
        raise UnsupportedOperation("Use fewer arithmetic operations or smaller factors.") from exc
    # A finite interval can settle a later comparison without establishing
    # a point estimate. Only erase its endpoints when arithmetic is undefined.
    unknown = (m | n | ~np.isfinite(out)) & ~undefined
    out[undefined] = np.nan
    if f.id in table.upper:
        top = table.upper[f.id].values
        top[undefined] = np.nan
        unknown &= ~np.isfinite(out) | (top != out)
    return out, unknown


def _peers(keys, within):
    if within:
        return keys.groupby(list(within), observed=True, dropna=False).ngroup().to_numpy(dtype=int)
    return np.zeros(len(keys), dtype=int)


def _percentiles(table, rule, ids, groups, scores):
    # Midrank of the weighted empirical distribution. All tied rows share
    # the same percentile, even at the boundaries of the selected top set.
    size = len(table.keys)
    weights = rule.weight or "equal"
    w = table.values[weights] if weights != "equal" else np.ones(len(table.may))
    if np.any(w[table.may] < 0):
        raise UnsupportedOperation("Percentile weights must be nonnegative.")
    bad = ~np.isfinite(w[:size]) | table.samples.changed(w)
    unstable = table.samples.any(table.may) != table.samples.all(table.must)
    unstable |= table.samples.any(table.may) & (
        table.samples.changed(scores) | bad | table.samples.any(table.missing[rule.column])
    )
    for k in (weights, rule.column):
        if k in table.upper:
            unstable |= table.samples.any(table.upper[k].values > table.values[k])
    tainted = np.isin(groups, groups[unstable])
    pct = np.full(size, np.nan)
    if len(ids):
        rows = pd.DataFrame(dict(peer=groups[ids], score=scores[ids], weight=w[ids]))
        mass = rows.groupby(["peer", "score"], sort=False).weight.transform("sum")
        cumulative = rows.groupby("peer", sort=False).weight.cumsum()
        end = cumulative.groupby([rows.peer, rows.score], sort=False).transform("max")
        total = rows.groupby("peer", sort=False).weight.transform("sum")
        pct[ids] = 1 - (end - mass / 2) / total.where(total > 0)
    # Missing weight withholds the percentile, never the original ranking.
    pct[tainted] = np.nan
    table.values["percentile"] = pct[table.samples.group]
    table.missing["percentile"] = tainted[table.samples.group]
    table.note(
        Note(
            "percentile",
            "Percentile counts worse peers and half the tied weight. "
            f"Weights use {weights} before any top cutoff.",
            key=weights,
        )
    )


def _rank(table, stage):
    rule = stage.rank
    s = table.samples
    size = len(s.keys)
    column = rule.column
    defined = np.isfinite(table.values[column])
    missing = table.missing[column] & ~defined
    # A common offset can change a threshold, but never the relative order.
    # Require the same benchmark key throughout each peer group.
    while column in table.translations:
        key, offset = table.translations[column]
        if not set(table.shared[offset]) <= set(rule.within):
            break
        column = key
    if column != rule.column:
        table.note(
            Note(
                "common_offset",
                "All peers use the same offset. Its value can vary without reordering them.",
            )
        )
    scores = table.values[column]
    scores = scores if rule.order == "asc" else -scores
    table.excluded["undefined_rank"] = int(
        (table.visible & ~defined[:size] & ~missing[:size]).sum()
    )
    table.visible &= defined[:size]
    table.may &= defined | missing
    table.must &= defined & ~missing
    groups = _peers(s.keys, rule.within)
    bounded = table.visible & table.missing[rule.column][:size]
    if bounded.any():
        table.bounded_peers = np.isin(groups, groups[bounded])
    ids = np.flatnonzero(table.visible)
    # Rows are initially in stable key order. Keys break display ties only.
    ids = ids[np.lexsort((ids, scores[ids], groups[ids]))]
    rank = np.zeros(size, dtype=int)
    ties = np.zeros(size, dtype=int)
    if len(ids):
        peers = groups[ids]
        starts = np.flatnonzero(np.r_[True, peers[1:] != peers[:-1]])
        groups_start = np.repeat(starts, np.diff(np.r_[starts, len(ids)]))
        cuts = np.flatnonzero(
            np.r_[True, (peers[1:] != peers[:-1]) | (scores[ids[1:]] != scores[ids[:-1]])]
        )
        counts = np.diff(np.r_[cuts, len(ids)])
        rank[ids] = np.repeat(cuts, counts) - groups_start + 1
        ties[ids] = np.repeat(counts, counts)
    table.rank, table.ties = rank, ties
    inputs, *args = intervals.rank_inputs(table, rule, scores, missing, column)
    # A later formula may reuse a familiar ID. Only a direct, named
    # measure on the games stage certifies the underlying shot basis.
    direct = stage.kind == "games" and column in stage.measures and not rule.weight
    bounds = possible_ranks(
        inputs,
        list(rule.within),
        *args,
        missing_best=missing_score_bound(column, rule.order) if direct else -np.inf,
    )
    table.open_ranks = table.open_keys or bool(table.omitted.keys() - set(rule.within))
    # A focus or top cutoff can hide most of the field. Save the count
    # before either projection, independently for each ranked population.
    # A fixed first place does not certify that every peer qualified.
    if (rule.focus_id or rule.percentile) and not table.open_ranks and len(ids):
        changed = (bounds.guaranteed != table.visible) | (bounds.possible != table.visible)
        counts = np.bincount(groups[ids], minlength=int(groups.max()) + 1)
        counts[groups[changed]] = 0
        table.peer_count = counts[groups]
    if rule.percentile:
        _percentiles(table, rule, ids, groups, scores)
        if table.open_ranks:
            table.values["percentile"][:] = np.nan
            table.missing["percentile"][:] = True
    if table.open_ranks:
        bounds.position_complete[:] = False
        bounds.ties_complete[:] = False
    table.bounds = bounds
    if rule.top:
        beyond = rank > rule.top
        table.excluded["below_cutoff"] = int((table.visible & beyond).sum())
        table.visible &= ~beyond
        if inputs is s and bounds.case_first is not None and not table.open_keys:
            # Restrict membership in each resolution, before collapsing the
            # alternatives. Keep ties and never promote an optional entrant.
            table.may &= bounds.case_first <= rule.top
            table.must &= bounds.case_last <= rule.top
        else:
            if not table.open_keys:
                table.may &= (bounds.possible & (bounds.first <= rule.top))[s.group]
            table.must &= (bounds.guaranteed & (bounds.last <= rule.top))[s.group]
        if table.open_ranks:
            table.must[:] = False
    table.order = ids[table.visible[ids]]


def finish(stage, table, *, dependent_budget=0):
    s = table.samples
    if table.omitted:
        table.excluded["withheld_subjects"] = sum(map(len, table.omitted.values()))
        if table.omitted.keys() - set(table.shape.keys):
            table.open_keys = True
    guard(len(table.keys), 100_000, "groups")
    guard(len(s.group) * len(table.shape.columns), 3_000_000, "intermediate values")
    for f in stage.compute:
        remaining_query_work()
        table.values[f.id], table.missing[f.id] = _formula(table, f)
        if f.op == "sum" and f.id in table.upper:
            table.sums[f.id] = f.args
        if f.op in {"sum", "difference"}:
            left, right = f.args
            if isinstance(left, str) and right in table.shared:
                table.translations[f.id] = (left, right)
    before = table.visible.sum()
    for test in stage.having:
        passed, unknown = _test(table, test)
        table.may &= passed | unknown
        table.must &= passed
        table.visible &= passed[: len(s.keys)]
    table.excluded["calculated_filters"] = int(before - table.visible.sum())
    table.eligible = s.any(table.may) == s.all(table.must)
    if table.open_keys:
        table.eligible[:] = False
        table.must[:] = False
    if stage.rank:
        if dependent_budget and stage.rank.top and s.decisions:
            choices.align_competitors(
                table, _peers(s.keys, stage.rank.within), stage.rank.top, dependent_budget
            )
            s = table.samples
        _rank(table, stage)
    else:
        table.order = np.flatnonzero(table.visible)
        if "window" in table.keys or "move" in table.keys or "stretch" in table.keys:
            # A postponed game can have a smaller ID than an earlier game.
            keys = [k for k in table.keys if k not in {"window", "move", "stretch"}]
            rows = (
                table.keys.iloc[table.order][keys].assign(
                    _day=table.values["last_date"][table.order]
                )
                if "last_date" in table.values
                else None
            )
            if rows is not None:
                table.order = rows.sort_values([*keys, "_day"], kind="stable").index.to_numpy()
    table.possible = s.any(table.may)
    table.assured = s.all(table.must)
    # An absent group has no point value. Only compare histories in which
    # the requested group can be selected. Its existence is a separate claim.
    table.changes = {
        k: s.changed(v, where=table.may) | s.changed(table.missing[k], where=table.may)
        for k, v in table.values.items()
    }
    for k, upper in table.upper.items():
        table.changes[k] |= s.any(table.may & (upper.values > table.values[k]))
    rows = table.order
    membership = (
        not table.open_keys
        and not table.omitted
        and bool(np.all((table.possible == table.assured) & (table.visible == table.assured)))
    )
    ranks = (
        None
        if table.bounds is None
        else membership
        and bool(
            table.bounds.position_complete[rows].all() and table.bounds.ties_complete[rows].all()
        )
    )
    settled = not any(flags[rows].any() for flags in table.changes.values())
    has_missing = any(mask[rows].any() for mask in table.missing.values())
    table.coverage = dict(
        complete=membership and ranks is not False and settled and not has_missing,
        membership_complete=membership,
        rank_complete=ranks,
        additional_possible_groups=None
        if table.open_keys or table.omitted
        else int(np.count_nonzero(table.possible & ~table.visible)),
    )
    if table.open_keys:
        table.note(
            Note(
                "unresolved_keys",
                "Unresolved keys or history may change these rows. Only "
                "verified records are shown.",
            )
        )
    if ranks is False:
        scope = rank_scope(stage.rank.top)
        if not len(rows):
            table.note(Note("no_positions", f"No verified positions for {scope}."))
        elif table.open_ranks:
            table.note(
                Note(
                    "evaluated_order",
                    f"Showing {scope} among evaluated groups only. "
                    "Unresolved competitors prevent confirming the order or cutoff.",
                )
            )
        elif table.omitted:
            table.note(
                Note(
                    "evaluated_only", "Only comparisons within evaluated subjects can be confirmed."
                )
            )
        elif table.bounded_peers is not None:
            table.note(
                Note(
                    "lower_bound_order",
                    f"Showing {scope} using the lower end of each bounded score for display. "
                    "Rank and tie checks use the entire range.",
                )
            )
        else:
            unsettled = "Ranks or ties" if membership else "Ranks, ties or membership"
            table.note(
                Note(
                    "provisional_rank",
                    f"Showing {scope} on verified inputs. {unsettled} may change.",
                    count=stage.rank.top,
                    key=stage.name,
                )
            )
    elif not membership:
        table.note(
            Note(
                "changing_membership",
                "The qualifying groups may change. Verified matches are shown.",
            )
        )
    if not settled:
        table.note(
            Note("marked_values", "Marked values can change when unresolved records are settled.")
        )
    if stage.rank and stage.rank.top and membership and not table.eligible.all():
        table.note(
            Note("wider_qualification", "Wider qualification is uncertain outside these ranks.")
        )
    if has_missing:
        table.note(
            Note(
                "missing_values",
                "Missing evidence is marked separately from zero or an undefined rate.",
            )
        )
    return table
