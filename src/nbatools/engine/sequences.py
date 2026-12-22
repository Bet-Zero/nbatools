"""Maximal runs and adjacent windows from the chronology preceding row filters."""

import numpy as np

from nbatools.engine.groups import Batch
from nbatools.engine.summary import ATTEMPTS


def sequence_batch(request, rows):
    ids = rows[request.subject + "_id"].to_numpy()
    # Input is newest first. Stable sorting keeps each subject chronological.
    order = np.argsort(ids, kind="stable")
    subject = ids[order]
    chronology = rows["_order"].to_numpy()[order]
    breaks = (subject[1:] != subject[:-1]) | (np.diff(chronology) != 1)
    if request.subject == "team":
        season = rows.season.to_numpy()[order]
        breaks |= season[1:] != season[:-1]
    starts = np.r_[0, np.flatnonzero(breaks) + 1]
    lengths = np.diff(np.r_[starts, len(order)])

    def meets_attempts(begin, end):
        # Sum only the attempts inside the contiguous run/window. A high-volume
        # season cannot qualify a particular stretch with fewer attempts.
        attempts = rows[ATTEMPTS[request.metric]].to_numpy(dtype=np.int64)[order]
        cumulative = np.r_[0, np.cumsum(attempts)]
        return cumulative[end] - cumulative[begin] >= request.min_attempts

    if request.sequence == "rolling":
        width = request.width
        # A run of length n has n-width+1 eligible starts. A failed or
        # uncertain condition splits the run before any windows are scored.
        valid = np.maximum(lengths - width + 1, 0)
        starts = np.repeat(starts - (valid.cumsum() - valid), valid) + np.arange(valid.sum())
        if request.min_attempts:
            starts = starts[meets_attempts(starts, starts + width)]
        return Batch(order, starts, np.full(len(starts), width), width=width)

    keep = lengths >= request.minimum
    if request.min_attempts:
        keep &= meets_attempts(starts, starts + lengths)
    if request.sequence == "current":
        keep &= chronology[starts] == 0
    if request.sequence == "longest":
        # Runs for each subject are newest first. Keep the earliest index
        # among equal lengths to prefer the most recent maximal run.
        first = np.flatnonzero(np.r_[True, np.diff(subject[starts]) != 0])
        counts = np.diff(np.r_[first, len(starts)])
        longest = np.repeat(np.maximum.reduceat(np.where(keep, lengths, 0), first), counts)
        candidates = np.flatnonzero(keep & (lengths == longest))
        _, which = np.unique(subject[starts[candidates]], return_index=True)
        keep = candidates[which]
    if request.sequence == "run_count":
        # Retain each qualifying game once for the run-count drill.
        order = order[np.repeat(keep, lengths)]
        _, offsets, counts = np.unique(ids[order], return_index=True, return_counts=True)
        _, runs = np.unique(subject[starts[keep]], return_counts=True)
        return Batch(order, offsets, counts, run_counts=runs)
    return Batch(order, starts[keep], lengths[keep])


def nonoverlapping(rows):
    occupied = {}
    selected = []
    for row in rows:
        subject = (row.player_id, row.team_id)
        seen = occupied.setdefault(subject, set())
        if seen.isdisjoint(row.game_ids):
            seen.update(row.game_ids)
            selected.append(row)
    return selected


def ambiguous_adjacency(request, rows):
    """Could skipping disputed appearances connect two hits or restore a current run?"""
    key = request.subject + "_id"
    gaps = rows.groupby(key, sort=False)[["_order", "_verified_order"]].diff()
    bridge = gaps["_verified_order"].eq(1) & gaps["_order"].gt(1)
    if request.sequence == "current":
        # A gap beyond a verified miss cannot affect the current run.
        first = rows.groupby(key, sort=False).cumcount()
        bridge |= rows["_order"].gt(0)
        bridge &= rows["_verified_order"].eq(first)
    return bridge.any()
