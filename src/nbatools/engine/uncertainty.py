"""Possible samples, keyed before evaluating numeric measures.

Each disputed match can be absent or present. Collapse equivalent ones into
counts and keep jointly affected groups together. A qualification minimum can
release verified games as well as the disputed game that meets the minimum.
Retain the verified sample separately when a window guarantees a replacement.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

import numpy as np
import pandas as pd

from nbatools.data.period_samples import credit_limits
from nbatools.deadlines import remaining_query_work
from nbatools.engine.qualification import floors
from nbatools.engine.selection import UnsupportedOperation
from nbatools.notes import Note

# Bound additional work independently of the verified calculation. Exceeding
# the budget leaves affected groups open, never a sampled or truncated proof.
MAX_RESOLUTIONS = 8192
MAX_ALTERNATIVES = 100_000
MAX_WORK = 2_000_000


@dataclass
class Samples:
    keys: pd.DataFrame
    group: np.ndarray
    games: np.ndarray
    totals: dict[str, np.ndarray]
    # Each matrix indexes jointly possible summaries. Rows are resolutions,
    # columns are groups. Groups outside a matrix can vary independently.
    joint: list[np.ndarray]
    # With guaranteed replacements, the verified-only summary can be
    # impossible as a final sample. These indices point to feasible defaults.
    resolved: np.ndarray | None = None
    # Groups on a bounded clock keep the independent facts in bit order.
    # Index zero excludes each disputed appearance. The other entries
    # follow in increasing mask order, including absent groups.
    decisions: dict[int, tuple] = field(default_factory=dict)

    def any(self, flags):
        result = np.zeros(len(self.keys), dtype=bool)
        np.logical_or.at(result, self.group, flags)
        return result

    def all(self, flags):
        return ~self.any(~flags)

    def changed(self, values, *, where=None):
        original = values[: len(self.keys)][self.group]
        same = (values == original) | (np.isnan(values) & np.isnan(original))
        return self.any(~same if where is None else where & ~same)


class Link(NamedTuple):
    """A record can contribute to a minimum or occupy an ordered slot."""

    rule: int
    amount: float
    room: int | None = None
    required: bool = False


def _links(request, facts, optional):
    """Compute remaining credits for each independent, undecided minimum.

    Use all selected facts for each floor, even if a different floor prevents
    that fact itself from appearing in an output group.
    """
    available = np.ones(len(facts), dtype=bool)
    links = defaultdict(list)
    deficits = []
    for keys, stat, minimum in floors(request):
        remaining_query_work()
        amounts = (
            np.ones(len(facts), dtype=int)
            if stat == "games"
            else facts[stat].to_numpy(dtype=float, na_value=np.nan)
        )
        unknown = np.isnan(amounts)
        if np.isinf(amounts).any() or (amounts < 0).any():
            return None
        code = facts.groupby(list(keys), observed=True).ngroup().to_numpy()
        low, high = credit_limits(stat)
        least = facts[low].to_numpy(dtype=float, na_value=np.nan) if low in facts else amounts
        most = facts[high].to_numpy(dtype=float, na_value=np.nan) if high in facts else amounts
        lower = np.bincount(code, weights=np.where(optional | np.isnan(least), 0, least))
        # Missing attempts can never undo a minimum already met.
        # Where the floor is open, keep the unknown credit on that key.
        upper = np.bincount(code, weights=np.where(np.isnan(most), minimum, most))
        available &= upper[code] >= minimum
        undecided = np.flatnonzero((lower < minimum) & (upper >= minimum))
        if not len(undecided):
            continue
        index = np.full(len(lower), -1)
        index[undecided] = np.arange(len(undecided)) + len(deficits)
        deficits.extend(minimum - lower[undecided])
        gate = index[code]
        for pos, i in enumerate(np.flatnonzero(gate >= 0)):
            if pos % 4096 == 0:
                remaining_query_work()
            links[i].append(Link(gate[i], amounts[i] if optional[i] or unknown[i] else 0))
    return available, links, deficits


def _window_links(windows, index, links, start):
    """Connect alternatives sharing the same limited slots, even across groups."""
    for window in windows:
        remaining_query_work()
        positions = index.get_indexer(window.index)
        # Require the replacement only when every candidate for this
        # subject still reaches this step. An omitted game could fill it.
        omitted = set(window.subject[(positions < 0) | ~window.retained])
        rules = {}
        candidates = zip(positions, window.subject, window.room, window.optional, strict=True)
        for pos, (i, person, room, optional) in enumerate(candidates):
            if pos % 4096 == 0:
                remaining_query_work()
            if i >= 0:
                rule = rules.setdefault(person, start + len(rules))
                links[i].append(
                    Link(rule, int(optional), room, not optional and person not in omitted)
                )
        start += len(rules)


def _components(groups, links):
    """Connect groups sharing a variable qualification or window decision."""
    parent = {}

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for i, (group, rules) in enumerate(zip(groups, links, strict=True)):
        if i % 4096 == 0:
            remaining_query_work()
        # Negative codes distinguish shared rules from output groups.
        keys = [-(link.rule + 1) for link in rules] + ([group] if group >= 0 else [])
        for key in keys:
            parent.setdefault(key, key)
            parent[root(key)] = root(keys[0])
    parts = defaultdict(list)
    for i, (group, rules) in enumerate(zip(groups, links, strict=True)):
        if group >= 0 or rules:
            parts[root(group if group >= 0 else -rules[0].rule - 1)].append(i)
    # Use stable group keys when allocating the shared query budget.
    # Input rows for different subjects can have identical dates and game IDs.
    return sorted(
        parts.values(),
        key=lambda part: min((groups[i] for i in part if groups[i] >= 0), default=-1),
    )


def _within_windows(windows, size):
    """A candidate needs room after every earlier confirmed and possible match.

    Room falls by one at each confirmed input, even if a later filter drops
    it. Among candidates with the same room, the optional inputs precede
    the single confirmed one. Only the former consume *additional* room
    for later candidates. If the window survives downstream filtering,
    a confirmed replacement must play whenever there is room for it.
    """
    valid = np.ones(size, dtype=bool)
    for levels in windows.values():
        used = 0
        for room in sorted(levels, reverse=True):
            optional, confirmed, required = levels[room]
            selected = optional + confirmed
            valid &= (selected == 0) | (used + selected <= room)
            if required:
                valid &= (confirmed > 0) | (used + optional >= room)
            used = used + optional
    return valid


def _choices(effects, deficits, size):
    """Enumerate simultaneous credits against independent rules."""
    # Enumerate counts using mixed radices. The first combination, all
    # disputed records absent, is already represented by the verified sums.
    choices = np.arange(1, size)
    counts = []
    tests = {}
    windows = defaultdict(dict)
    replacement = False
    for (variable, _, rules, _), n in effects.items():
        count = choices % (n + 1) if variable else np.full(size - 1, n)
        counts.append(count)
        if variable:
            choices //= n + 1
        for rule, amount, room, required in rules:
            if room is None:
                tests[rule] = tests.get(rule, 0) + amount * count
            else:
                levels = windows[rule]
                extra, held, must = levels.get(room, (0, 0, False))
                levels[room] = (extra + count, held, must) if amount else (extra, count, required)
                replacement |= required
    passed = {k: v >= deficits[k] for k, v in tests.items()}
    return counts, passed, windows, replacement


def _increments(groups, links, credits, optional, deficits, width):
    """Yield group numbers and the additional counts and sums in each resolution."""
    budget = MAX_WORK
    # Reserve one conservative alternative per affected group even if
    # earlier components exhaust the enumeration budget.
    capacity = MAX_ALTERNATIVES - len(np.unique(groups[groups >= 0]))
    for component in _components(groups, links):
        remaining_query_work()
        ids = sorted({groups[i] for i in component if groups[i] >= 0})
        if not ids:
            continue
        # Records with the same effects on every test and sum are interchangeable.
        effects = Counter()
        open_rules = set()
        for i in component:
            rules = tuple(links[i])
            if not optional[i] and any(np.isnan(link.amount) for link in rules):
                # Known games stay together. One switch per missing floor
                # admits either outcome without inventing a shot count.
                open_rules.update(link.rule for link in rules if np.isnan(link.amount))
                rules = tuple(
                    link._replace(amount=0) if np.isnan(link.amount) else link for link in rules
                )
            effects[optional[i], groups[i], rules, credits[i] if groups[i] >= 0 else ()] += 1
        for rule in sorted(open_rules):
            effects[True, -1, (Link(rule, deficits[rule]),), ()] += 1
        if any(np.isnan(link.amount) for _, _, rules, _ in effects for link in rules):
            yield ids, None, False, "Some groups lack attempt evidence needed to decide a minimum."
            continue
        size = 1
        for (variable, *_), n in effects.items():
            if variable:
                size *= n + 1
                if size > MAX_RESOLUTIONS:
                    break
        work = size * sum(len(rules) + width for _, _, rules, _ in effects)
        # The verified case and the reserved alternative are already covered.
        extra = (size - 2) * len(ids)
        if size > MAX_RESOLUTIONS or extra > capacity or work > budget:
            yield (
                ids,
                None,
                False,
                Note(
                    "sample_limit",
                    "Some groups have too many possible samples to resolve "
                    "within the query budget.",
                ),
            )
            continue
        capacity -= extra
        budget -= work
        counts, passed, windows, replacement = _choices(effects, deficits, size)
        index = {g: i for i, g in enumerate(ids)}
        offset = np.zeros((size - 1, len(ids), width))
        for (_, group, rules, values), count in zip(effects, counts, strict=True):
            if group < 0:
                continue
            for link in rules:
                if link.room is None:
                    count = np.where(passed[link.rule], count, 0)
            # A missing credit matters only if that record enters the sample.
            vector = np.asarray(values, dtype=float)
            offset[:, index[group]] += np.where(count[:, None] > 0, count[:, None] * vector, 0)
        if windows:
            offset = offset[_within_windows(windows, size - 1)]
            if not len(offset):
                yield ids, None, False, "Some ordered game selections could not be reconciled."
                continue
        yield ids, offset, replacement, None


def _affected(request, matched, possible, keys, inputs, windows):
    """Retain compact input columns for subjects with uncertain matches."""
    subject = request.subject + "_id"
    needed = set(keys)
    columns = set(inputs)
    for fields, stat, _ in floors(request):
        needed.update(fields)
        if stat != "games":
            columns.add(stat)
            columns.update(k for k in credit_limits(stat) if k in matched)
    if not needed.issubset(possible):
        return None
    cols = sorted(needed | columns)
    additions = possible.reindex(columns=cols)
    if "side_disputed" in possible and possible.side_disputed.eq(True).any():
        # Team identity, outcome and impact depend on the side of the game.
        # An unavailable credit cannot taint independent personal measures.
        if needed - {subject, "game_id", "season", "month", "decade"}:
            return None
        for col in columns & {"wl", "plus_minus", *credit_limits("plus_minus")}:
            additions[col] = additions[col].mask(possible.side_disputed.eq(True))
    if any(floors(request)):
        # Project first. A career can have hundreds of columns but only
        # the measure and floor inputs are needed for these subjects.
        affected = set(possible[subject])
        for _, stat, _ in floors(request):
            if stat != "games" and stat in matched and matched[stat].isna().any():
                affected.update(matched.loc[matched[stat].isna(), subject])
        known = matched.reindex(columns=cols).loc[matched[subject].isin(affected)]
        facts = pd.concat([known, additions])
    else:
        facts = additions
    if facts[list(needed)].isna().any().any():
        return None
    optional = np.arange(len(facts)) >= len(facts) - len(additions)
    rules = _links(request, facts, optional)
    if rules is None:
        return None
    available, links, deficits = rules
    # A failed row may still supply credits to a different floor.
    linked = np.zeros(len(facts), dtype=bool)
    linked[list(links)] = True
    keep = (available & (optional | linked)) | (optional & linked)
    active = facts[keep]
    rules = [links.get(i, []) for i in np.flatnonzero(keep)]
    if windows:
        _window_links(windows, active.index, rules, len(deficits))
    return active, optional[keep], available[keep], rules, deficits


def possible_samples(request, matched, selection, keys, games, totals):
    """Append bounded alternatives to the original grouped inputs, before formulas."""
    n = len(keys)
    possible = selection.unresolved
    base = Samples(keys, np.arange(n), games, totals, [])
    if possible is None or selection.uncertain:
        return base
    facts = _affected(request, matched, possible, keys.columns, totals, selection.windows)
    if facts is None:
        selection.uncertain = True
        selection.note(
            Note(
                "unresolved_comparison",
                "Unresolved grouping or qualification inputs prevent a reliable comparison.",
            )
        )
        return base
    active, optional, available, links, deficits = facts
    if active.empty:
        return base
    extra_keys = active.loc[available, keys.columns].drop_duplicates().sort_values(list(keys))
    all_keys = pd.concat([keys, extra_keys], ignore_index=True).drop_duplicates(ignore_index=True)
    if len(all_keys) > 100000:
        raise UnsupportedOperation("Choose fewer seasons or grouping keys (100,000 groups).")
    groups = pd.MultiIndex.from_frame(all_keys).get_indexer(
        pd.MultiIndex.from_frame(active[keys.columns])
    )
    groups[~available] = -1
    # Use one vector of additive inputs per record. The same formulas run on
    # every set of totals, including averages, signed values and shooting rates.
    values = [np.ones(len(active), dtype=int)]
    for key in totals:
        column = active[key]
        if key == "wl":
            column = column.eq("W").astype("boolean").mask(column.isna())
        values.append(column.to_numpy(dtype=float, na_value=np.nan))
    credits = list(zip(*values, strict=True))
    width = len(values)
    original = np.zeros((len(all_keys), width))
    original[:n] = np.column_stack([games, *totals.values()])
    ids = [np.arange(len(all_keys))]
    cases = [original]
    joint = []
    open_groups = np.zeros(len(all_keys), dtype=bool)
    start = len(all_keys)
    resolved = None
    for indices, delta, replacement, reason in _increments(
        groups, links, credits, optional, deficits, width
    ):
        if delta is None:
            selection.note(reason)
            open_groups[indices] = True
            continue
        count = len(delta) * len(indices)
        if replacement:
            if resolved is None:
                resolved = np.arange(len(all_keys))
            resolved[indices] = np.arange(start, start + len(indices))
        if len(indices) > 1:
            joint.append(
                np.vstack([indices, np.arange(start, start + count).reshape(-1, len(indices))])
            )
        cases.append((original[indices] + delta).reshape(-1, width))
        ids.append(np.tile(indices, len(delta)))
        start += count
    if open_groups.any():
        # Widen each input that could move to unknown. This covers *every*
        # omitted resolution, including interior subsets whose credits cancel.
        # Invariant inputs stay usable by independent formulas and tests.
        indices = np.flatnonzero(open_groups)
        change = np.zeros_like(original, dtype=bool)
        rows = (groups >= 0) & open_groups[groups]
        for i, column in enumerate(values):
            np.logical_or.at(change[:, i], groups[rows], column[rows] != 0)
        cases.append(np.where(change[indices], np.nan, original[indices]))
        ids.append(indices)
        selection.note(
            Note(
                "unknown_inputs", "Inputs that could change in these groups are treated as unknown."
            )
        )
    inputs = np.concatenate(cases)
    return Samples(
        all_keys,
        np.concatenate(ids),
        inputs[:, 0] if open_groups.any() else inputs[:, 0].astype(int),
        {k: inputs[:, i] for i, k in enumerate(totals, 1)},
        joint,
        resolved,
    )
