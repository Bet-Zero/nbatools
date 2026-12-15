"""Preserve the identity of a disputed fact across stages of a study."""

from collections import defaultdict

import numpy as np

from nbatools.engine.selection import UnsupportedOperation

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
    if len(space) > MAX_CHOICES:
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


def link(samples):
    """Rebuild synchronized groups after a comparison or aggregation."""
    if not samples.decisions:
        return
    inputs = alternatives(samples)
    groups = defaultdict(list)
    for i, space in samples.decisions.items():
        groups[space].append(inputs[i])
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
        f"Withheld {count} {stage.subject}{'s' if count != 1 else ''} ({examples}"
        f"{', …' if count > 5 else ''}) due to {reason}. "
        "Narrow the seasons or window to check these groups."
    )
