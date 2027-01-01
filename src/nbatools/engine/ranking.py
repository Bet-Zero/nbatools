"""Competition ranks across possible samples. Smaller normalized scores win."""

from dataclasses import dataclass

import numpy as np

from nbatools.deadlines import remaining_query_work
from nbatools.engine.uncertainty import Samples


def rank_scope(top):
    if top == 1:
        return "the top rank"
    return f"the top {top} ranks" if top else "the order"


@dataclass(frozen=True)
class RankBounds:
    possible: np.ndarray
    guaranteed: np.ndarray
    first: np.ndarray
    last: np.ndarray
    position_complete: np.ndarray
    ties_complete: np.ndarray
    # Conditional positions retain the companions of each individual sample.
    # A group can miss the cutoff in one timeline and lead in another.
    case_first: np.ndarray | None
    case_last: np.ndarray | None


def _peer_blocks(samples, peers):
    """Only groups in the same competition can change one another's rank."""
    for block in samples.joint:
        codes = peers[block[0]]
        order = np.argsort(codes, kind="stable")
        breaks = np.flatnonzero(np.diff(codes[order])) + 1
        for columns in np.split(order, breaks):
            if len(columns) > 1:
                yield block[:, columns]


def _counts(peers, witnesses, group, scores):
    """Count peers strictly ahead and ahead-or-equal without a pairwise join."""
    if not peers.any():
        ordered = np.sort(witnesses)
        return np.stack([np.searchsorted(ordered, scores, side) for side in ("left", "right")])
    points = np.rec.fromarrays([peers, witnesses], names="peer,value")
    points.sort()
    targets = np.rec.fromarrays([peers[group], scores], names="peer,value")
    sizes = np.bincount(peers)
    start = sizes.cumsum() - sizes
    return np.stack(
        [np.searchsorted(points, targets, side) - start[peers[group]] for side in ("left", "right")]
    )


def _positions(group, peers, targets, competitors, reduce, blocks):
    """Bound the first and last position of the tied set, including the subject.

    In an independent block, the kth opponent can beat a threshold in some
    resolution iff the best kth score beats it. Use the worst kth score for
    'in every resolution'. For a subject inside a block, replace those
    witnesses with its actual companions in the very same resolution.
    """
    witnesses = np.full(len(peers), np.inf if reduce == np.minimum else -np.inf)
    reduce.at(witnesses, group, competitors)
    for block in blocks:
        witnesses[block[0]] = reduce.reduce(np.sort(competitors[block], axis=1), axis=0)
    counts = _counts(peers, witnesses, group, targets)
    own = witnesses[group]
    counts[0] -= own < targets
    counts[1] -= own <= targets
    for block in blocks:
        remaining_query_work()
        projected = witnesses[block[0]]
        # Undo single-group subtraction before replacing the entire block.
        for i, side in enumerate(("left", "right")):
            compare = np.less if i == 0 else np.less_equal
            counts[i, block] += compare(projected, targets[block])
            counts[i, block] -= np.searchsorted(projected, targets[block], side)
            for j, row in enumerate(block):
                if j % 512 == 0:
                    remaining_query_work()
                own = competitors[row]
                scores = targets[row]
                counts[i, row] += np.searchsorted(np.sort(own), scores, side) - compare(own, scores)
    # Worst competitors give the subject its best position, and vice versa.
    across = np.minimum if reduce == np.maximum else np.maximum
    ranks = np.full((2, len(peers)), len(peers) + 1 if across == np.minimum else 0)
    for lower, result in zip(counts, ranks, strict=True):
        # An absent, disqualified or undefined group cannot occupy a rank.
        valid = targets != np.inf
        across.at(result, group[valid], 1 + lower[valid])
    return ranks, 1 + counts[0]


def missing_score_bound(column: str, order: str) -> float:
    """Best normalized score an unobserved competitor could post.

    Plain makes divided by attempts can tie 100% but never beat it
    (and similarly at zero in ascending order). This is not a proposed
    score, nor a promise about eligibility, attempts, or the size of a
    tie. Weighted rates and derived columns do not inherit these limits.
    """
    if column in {"fg_pct", "fg3_pct", "ft_pct"}:
        return -1.0 if order == "desc" else 0.0
    return -np.inf


def possible_ranks(
    samples: Samples, within, scores, missing, may_qualify, must_qualify, *, missing_best=-np.inf
):
    """Compare before rounding. Unknown scores can compete, undefined ones cannot."""
    peers = (
        samples.keys.groupby(within, observed=True).ngroup().to_numpy()
        if within
        else np.zeros(len(samples.keys), dtype=int)
    )
    defined = ~np.isnan(scores)
    best = np.where(may_qualify & defined, scores, np.inf)
    best[may_qualify & missing] = missing_best
    worst = np.where(must_qualify & defined, scores, np.inf)
    possible = samples.any(best != np.inf)
    guaranteed = samples.all(worst != np.inf)
    blocks = list(_peer_blocks(samples, peers))
    # A verified-only preview is one whole board. Never combine its
    # incomplete windows with other subjects' guaranteed replacements.
    group = samples.group
    if samples.resolved is not None:
        n = len(peers)
        preview_low, _ = _positions(group[:n], peers, best[:n], worst[:n], np.maximum, [])
        preview_high, _ = _positions(group[:n], peers, best[:n], best[:n], np.minimum, [])
        best[:n] = best[samples.resolved]
        worst[:n] = worst[samples.resolved]
    low, case_first = _positions(group, peers, best, worst, np.maximum, blocks)
    high, case_last = _positions(group, peers, best, best, np.minimum, blocks)
    if samples.resolved is not None:
        low = np.minimum(low, preview_low)
        high = np.maximum(high, preview_high)
        case_first = case_last = None
    first, earliest_end = low
    last, latest_end = high
    fixed = ~possible | (guaranteed & (first == last))
    return RankBounds(
        possible,
        guaranteed,
        first,
        last,
        fixed,
        ~possible | (fixed & (earliest_end == latest_end)),
        case_first,
        case_last,
    )


def verified_order(request, plan, rows, batch, eligible, peers, scores):
    """Apply the analytical cutoff with ties even when only a preview is possible."""
    if not plan.rank_by:
        if getattr(request, request.subject + "_ids") and len(eligible):
            order, _, _ = batch.order(request, rows)
            eligible = order[np.isin(order, eligible)]
        return eligible, {}, {}, 0
    keys = list(peers.columns)
    peers = peers.iloc[eligible].copy()
    peers["score"] = scores[eligible]
    grouped = peers.groupby(keys, observed=True).score if keys else peers.score
    peers["rank"] = grouped.rank(ascending=request.rank == "asc", method="min")
    peers["ties"] = peers.groupby([*keys, "score"], observed=True).score.transform("size")
    peers = peers.sort_values([*keys, "rank"], kind="stable")
    extra = 0
    if plan.top:
        peers = peers[peers["rank"] <= plan.top]
        positions = peers.groupby(keys, observed=True).cumcount() if keys else np.arange(len(peers))
        extra = int((positions >= plan.top).sum())
    return peers.index.to_numpy(), peers["rank"], peers["ties"], extra
