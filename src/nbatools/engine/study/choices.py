"""Preserve the identity of a disputed fact across stages of a study."""

from collections import defaultdict
from dataclasses import replace

import numpy as np

from nbatools.deadlines import remaining_query_work
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.uncertainty import MAX_ALTERNATIVES, MAX_RESOLUTIONS
from nbatools.notes import Note

MAX_CHOICES = 8


def facts(stage, rows):
    """An unknown appearance has the same meaning in every sample of this game.

    Keep other unresolved predicates separate. A missing period credit or
    a disputed opponent is not evidence of full-game nonparticipation.
    """
    subject = stage.subject + "_id"
    periods = rows.period if "period" in rows else [None] * len(rows)
    return [
        (
            stage.subject,
            int(who),
            stage.season_type,
            str(game),
            period,
            None if state == "unknown" else stage.name,
        )
        for who, game, state, period in zip(
            rows[subject], rows.game_id, rows.participation, periods, strict=True
        )
    ]


def alternatives(samples):
    """Sparse lookup for groups with additional possible inputs."""
    out = {}
    n = len(samples.keys)
    for offset, i in enumerate(samples.group[n:], n):
        out.setdefault(i, [i]).append(offset)
    return out


def union(*spaces):
    return tuple(dict.fromkeys(item for space in spaces for item in space))


def project(space, local):
    """Translate each assignment to its local mask, broadcasting irrelevant facts."""
    # The eight-turn bound applies before expanding game timelines.
    # Projections of already summarized alternatives use the existing
    # resolution budget. Joining shared bits costs less than a product.
    if (1 << len(space)) > MAX_RESOLUTIONS:
        raise UnsupportedOperation(
            "Too many linked appearance decisions. Choose fewer seasons or a smaller sample."
        )
    cases = np.arange(1 << len(space))
    if space == local:
        return cases
    mask = np.zeros_like(cases)
    for bit, key in enumerate(local):
        mask |= ((cases >> space.index(key)) & 1) << bit
    return mask


def predicate(space, active):
    """Carry only the decisions that can change this membership test."""
    if len(space) < 2:
        return space, active
    for bit in reversed(range(len(space))):
        halves = active.reshape(-1, 2, 1 << bit)
        if np.array_equal(halves[:, 0], halves[:, 1]):
            space = space[:bit] + space[bit + 1 :]
            active = halves[:, 0].flatten()
    return space, active


def link(samples):
    """Rebuild synchronized groups after a comparison or aggregation."""
    if not samples.decisions:
        return
    inputs = alternatives(samples)
    groups = defaultdict(list)
    for i, space in samples.decisions.items():
        joint = groups[frozenset(space)]
        first = samples.decisions[joint[0][0]] if joint else space
        positions = inputs[i]
        if first != space:
            positions = np.asarray(positions)[project(first, space)]
        joint.append(positions)
    samples.joint = [np.asarray(a).T for a in groups.values() if len(a) > 1]


def omit(stage, selection, rows, ids, reason):
    """A subject outside the bound remains a competitor, never an implicit loss."""
    field = stage.subject + "_id"
    name = "player_name" if stage.subject == "player" else "team_abbr"
    affected = rows[rows[field].isin(ids)].drop_duplicates(field)
    if not len(affected):
        return
    labels = affected[name] if name in rows else affected[field]
    selection.omitted.update(zip(affected[field], labels, strict=True))
    examples = ", ".join(str(v) for v in labels.iloc[:5])
    count = len(affected)
    selection.note(
        Note(
            "withheld",
            f"Withheld {count} {stage.subject}{'s' if count != 1 else ''} ({examples}"
            f"{', …' if count > 5 else ''}) due to {reason}. "
            "Narrow the seasons or window to check these groups.",
            count=count,
        )
    )


def over_budget(overhead, remaining):
    """Keep small independent expansions. Leave equal-cost subjects together.

    Global base-record limits still apply. Never sample alternatives of a
    retained subject, or decide omissions by a statistic or a player ID.
    """
    if not overhead or sum(overhead.values()) <= remaining:
        return set()
    spent = 0
    for cost in sorted(overhead.values()):
        spent += cost
        if spent > remaining:
            return {who for who, n in overhead.items() if n >= cost}
    return set()


def align_competitors(table, peers, top, budget):
    """When a cutoff feeds a later step, include the rivals' decisions.

    If a disputed score can switch the winner, even a fixed opponent has
    conditional membership. Expand only bounded, fully enumerated peer sets.
    Keep the first row of every group in place for paging and inspection.
    """
    source = table.samples
    if not source.decisions or table.open_keys or source.resolved is not None:
        return
    options = alternatives(source)
    if options.keys() != source.decisions.keys():
        # Compact count proofs do not have independent decision identities.
        return
    size = len(source.keys)
    width = max(len(table.shape.columns), 1)
    room = min(MAX_ALTERNATIVES + size, min(budget, 3_000_000) // width) - len(source.group)
    if room <= 0:
        return
    groups = defaultdict(list)
    for i in np.flatnonzero(source.any(table.may)):
        groups[peers[i]].append(i)
    decisions = source.decisions.copy()
    aligned = {}
    for ids in groups.values():
        if len(ids) <= top:
            continue
        remaining_query_work()
        facts = ()
        for i in ids:
            facts = union(facts, decisions.get(i, ()))
            if (1 << len(facts)) > MAX_RESOLUTIONS:
                break
        cases = 1 << len(facts)
        if cases == 1 or cases > MAX_RESOLUTIONS:
            continue
        extra = sum(cases - (1 << len(decisions.get(i, ()))) for i in ids)
        if not extra or extra > room:
            continue
        room -= extra
        for i in ids:
            local = decisions.get(i, ())
            if local != facts:
                aligned[i] = np.asarray(options.get(i, [i]))[project(facts, local)]
                decisions[i] = facts
    if not aligned:
        return
    offsets = [np.arange(size)]
    for i in range(size):
        if i in aligned:
            offsets.append(aligned[i][1:])
        elif i in options:
            offsets.append(options[i][1:])
    index = np.concatenate(offsets)

    # Never mutate another stage's arrays (derive initially shares samples).
    def take(mapping):
        return {k: v[index] for k, v in mapping.items()}

    table.samples = replace(
        source,
        group=source.group[index],
        games=source.games[index],
        totals=take(source.totals),
        joint=[],
        decisions=decisions,
    )
    link(table.samples)
    table.may, table.must = table.may[index], table.must[index]
    table.values, table.missing = take(table.values), take(table.missing)
    table.ratios = {k: tuple(v[index] for v in pair) for k, pair in table.ratios.items()}
    table.upper = {k: v.take(index) for k, v in table.upper.items()}
    for parent, rows in table.parents.items():
        if isinstance(rows, np.ndarray):
            previous = table.parent_cases.get(parent)
            table.parent_cases[parent] = index if previous is None else previous[index]
