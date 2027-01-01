"""Summarize each group once, then qualify and rank full, unpaged columns."""

import operator
from dataclasses import dataclass, field, replace

import numpy as np

from nbatools.data.clubs import named_club, sample_clubs
from nbatools.data.period_samples import credit_limits
from nbatools.deadlines import remaining_query_work
from nbatools.engine.analysis import AnalysisRequest, StatLine
from nbatools.engine.groups import Batch
from nbatools.engine.models import MissingGroup, PlayerGameResult, PlayerRow
from nbatools.engine.qualification import eligible_rows
from nbatools.engine.ranking import (
    RankBounds,
    missing_score_bound,
    possible_ranks,
    rank_scope,
    verified_order,
)
from nbatools.engine.selection import UnsupportedOperation, qualification_clocks
from nbatools.engine.summary import RATES, drill_games, measurement, number, sample
from nbatools.engine.support import explain
from nbatools.engine.uncertainty import possible_samples
from nbatools.notes import Note
from nbatools.statistics.aggregate_metrics import shooting_basis
from nbatools.statistics.stat_lines import MEASURES, VERSION

COMPARE = {op: getattr(operator, op) for op in ("gt", "ge", "lt", "le", "eq", "ne")}


InputRange = tuple[float, float] | None
GroupRanges = tuple[np.ndarray, np.ndarray]


@dataclass(frozen=True)
class RowEvidence:
    sample_complete: bool
    uncertain_measures: tuple[str, ...]
    eligibility_complete: bool
    membership_complete: bool
    position_complete: bool | None
    ties_complete: bool | None
    verified_rank: int | None
    verified_tied: int | None
    rank_range: tuple[int, int] | None
    value_ranges: dict[str, tuple[float, float]]
    rate_ranges: dict[str, tuple[InputRange, InputRange]] = field(default_factory=dict)


@dataclass(frozen=True)
class RankedRow(PlayerRow):
    evidence: RowEvidence | None = None


@dataclass(frozen=True)
class StatRow(RankedRow):
    tied: int | None = None
    values: dict = field(default_factory=dict)
    missing: tuple[str, ...] = ()
    rate_inputs: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Stage:
    """Lineage on the enclosing generation and definition version, before paging."""

    name: str
    source: str
    keys: tuple[str, ...]
    rows: int
    complete: bool


@dataclass(frozen=True)
class RankedResult(PlayerGameResult):
    membership_complete: bool = True
    rank_complete: bool | None = None
    additional_possible_groups: int | None = 0
    possible_entrants: tuple[str, ...] = ()
    display_complete: bool | None = None
    population_note: str | None = None


@dataclass(frozen=True)
class StatResult(RankedResult):
    definition_version: str = VERSION
    qualified_group_count: int = 0
    extra_ties: int = 0
    columns: tuple = ()
    stages: tuple[Stage, ...] = ()


def legacy_ranking(request):
    """Share the proof for equivalent full-game ranks, preserving legacy floors and limits."""
    if (
        not request.rank
        or request.sequence
        or request.split_by_player
        or request.period
        or request.basis != "game"
        or request.subject not in request.groups
    ):
        return None
    columns = legacy_columns(request, MEASURES)
    if not columns:
        return None
    return StatLine(
        version=VERSION,
        measures=columns,
        rank_by=columns[0],
        top=request.limit if request.include_ties else None,
    )


def legacy_columns(request, measures):
    metric, calc = request.metric, request.calculation
    # A subject occurs once per game. These older API names express the
    # same operations on this grain, even if the request chose a different
    # metric for its supporting sample.
    if calc in {"count", "games", "distinct_games", "team_games"}:
        columns = ["games"]
    elif calc in {"wins", "losses"}:
        columns = [calc]
    elif calc == "record":
        columns = ["win_pct", "wins", "losses"]
    else:
        if metric in RATES and calc == "average":
            calc = "rate"
        columns = [
            spec.id
            for spec in measures.values()
            if (spec.metric, spec.calculation) == (metric, calc)
        ]
    return columns


def totals_for(batch, rows, inputs):
    """Only materialize required totals. A missing credit poisons just its column."""
    return {
        key: batch.reduce(rows[key].to_numpy(dtype=float, na_value=np.nan))
        if key in rows
        else np.full(len(batch.starts), np.nan)
        for key in inputs
    }


def calculate(samples, columns):
    """One definition for both the verified and the possible grouped inputs."""
    totals = samples.totals
    wins = totals.get("wl")
    losses = samples.games - wins if wins is not None else None
    values, missing = {}, {}
    for spec in columns:
        remaining_query_work()
        denominator = None
        if spec.calculation == "count":
            values[spec.id] = samples.games
        elif spec.calculation in ("wins", "losses"):
            values[spec.id] = wins if spec.calculation == "wins" else losses
        else:
            # Empty placeholders for potential new groups cannot qualify.
            total, average, _, denominator = measurement(
                spec.metric, totals, samples.games.clip(min=1), wins, losses
            )
            values[spec.id] = total if spec.calculation == "total" else average
        missing[spec.id] = np.isnan(values[spec.id])
        if denominator is not None:
            # A known zero denominator settles the test even when the
            # numerator is unavailable. An unknown denominator does not.
            missing[spec.id] &= denominator != 0
    return values, missing


def compare_limits(sign, lo, top, other, high):
    """Return true for the whole interval, or mark possible changes inside it."""
    if sign in ("eq", "ne"):
        overlap = (top >= other) & (lo <= high)
        equal = (top == lo) & (high == other) & (top == high)
        return (equal if sign == "eq" else ~overlap), overlap & ~equal
    op = COMPARE[sign]
    a = op(lo, high)
    b = op(top, other)
    return a & b, a ^ b


def filter_groups(plan, values, missing, samples):
    # Even an unbounded addition cannot remove existing games.
    games = samples.games
    unknown = np.isnan(games)
    may = (games > 0) | unknown
    must = games > 0
    must[unknown] = games[samples.group[unknown]] > 0
    for test in plan.having:
        value = values[test.column]
        limits = credit_limits("minutes")
        if test.column in ("total_minutes", "avg_minutes") and limits[0] in samples.totals:
            index = 0 if test.column == "total_minutes" else 1
            low, high = (
                measurement(
                    "minutes", {"minutes": samples.totals[key]}, games.clip(min=1), None, None
                )[index]
                for key in limits
            )
            passed, variable = compare_limits(test.op, low, high, test.value, test.value)
            unknown = np.isnan(low) | np.isnan(high)
            must &= passed & ~unknown
            may &= passed | variable | unknown
            continue
        # Undefined is outside both comparisons. Unknown may pass unless
        # another test eliminates this same resolution of the sample.
        passed = ~np.isnan(value) & COMPARE[test.op](value, test.value)
        may &= passed | missing[test.column]
        must &= passed
    return may, must


def explain_inputs(selection, plan, columns, values, missing, may, must, size, eligible):
    unresolved = (may & ~must)[:size]
    if unresolved.any():
        labels = dict.fromkeys(
            MEASURES[t.column].label
            for t in plan.having
            if missing[t.column][:size][unresolved].any()
        )
        selection.note(
            Note(
                "qualification_unknown",
                f"Qualification unresolved for {int(unresolved.sum())} groups. "
                f"Missing inputs for {', '.join(labels)}.",
            )
        )
    filtered = {t.column for t in plan.having}
    for spec in columns:
        if missing[spec.id][eligible].any():
            count = int(missing[spec.id][eligible].sum())
            selection.note(
                Note(
                    "missing_input",
                    f"{spec.label} unavailable for {count} groups.",
                    key=spec.id,
                    count=count,
                )
            )
        if spec.calculation == "rate" and spec.metric != "win_pct":
            undefined = np.isnan(values[spec.id]) & ~missing[spec.id]
            if (undefined[:size] if spec.id in filtered else undefined[eligible]).any():
                selection.note(
                    Note(
                        "zero_attempts",
                        f"{spec.label} is undefined with zero attempts.",
                        key=spec.id,
                    )
                )


@dataclass(frozen=True)
class Assessment:
    """Evidence by group before paging, including groups missing from the verified list."""

    sample_fixed: np.ndarray
    changed: dict[str, np.ndarray]
    eligibility_fixed: np.ndarray
    membership_fixed: np.ndarray
    position_fixed: np.ndarray | None
    ties_fixed: np.ndarray | None
    additions: int | None
    membership_complete: bool
    rank_complete: bool | None
    complete: bool
    bounds: RankBounds | None
    ranges: dict[str, GroupRanges]
    rate_ranges: dict[str, tuple[GroupRanges, GroupRanges]]
    candidates: np.ndarray

    def evidence(self, idx, rank, tied):
        bounds = self.bounds
        interval = None
        if bounds and bounds.guaranteed[idx] and not bounds.position_complete[idx]:
            interval = int(bounds.first[idx]), int(bounds.last[idx])
        rates = {}
        for key, pair in self.rate_ranges.items():
            if all(np.isfinite(lo[idx]) for lo, _ in pair):
                limits = tuple(
                    (float(lo[idx]), float(hi[idx])) if lo[idx] != hi[idx] else None
                    for lo, hi in pair
                )
                if any(limits):
                    rates[key] = limits
        return RowEvidence(
            rate_ranges=rates,
            sample_complete=bool(self.sample_fixed[idx]),
            uncertain_measures=tuple(k for k, v in self.changed.items() if v[idx]),
            eligibility_complete=bool(self.eligibility_fixed[idx]),
            membership_complete=bool(self.membership_fixed[idx]),
            position_complete=None
            if self.position_fixed is None
            else bool(self.position_fixed[idx]),
            ties_complete=None if self.ties_fixed is None else bool(self.ties_fixed[idx]),
            verified_rank=rank,
            verified_tied=tied,
            rank_range=interval,
            value_ranges={
                k: (float(lo[idx]), float(hi[idx]))
                for k, (lo, hi) in self.ranges.items()
                if self.changed[k][idx] and np.isfinite(lo[idx]) and np.isfinite(hi[idx])
            },
        )


def _limits(samples, values):
    """Bound one column across the same alternatives used to prove membership."""
    remaining_query_work()
    lo = np.full(len(samples.keys), np.inf)
    hi = np.full(len(samples.keys), -np.inf)
    finite = np.isfinite(values)
    np.minimum.at(lo, samples.group[finite], values[finite])
    np.maximum.at(hi, samples.group[finite], values[finite])
    # Unknown facts and undefined rates cannot support a finite interval.
    lo[samples.any(~finite)] = np.nan
    return lo, hi


def assess(request, plan, samples, values, missing, may, must, within, order, unbounded):
    """Prove the claims about the full answer before applying any display limit."""
    sample_fixed = ~samples.changed(samples.games)
    changed = {k: samples.changed(v) | samples.changed(missing[k]) for k, v in values.items()}
    possible = samples.any(may)
    assured = samples.all(must)
    eligible = possible == assured
    positions = ties = bounds = None
    if plan.rank_by:
        column = plan.rank_by
        scores = values[column]
        if not unbounded and (not eligible.all() or changed[column].any() or missing[column].any()):
            bounds = possible_ranks(
                samples,
                within,
                scores if request.rank == "asc" else -scores,
                missing[column],
                may,
                must,
                missing_best=missing_score_bound(column, request.rank),
            )
            positions, ties = bounds.position_complete, bounds.ties_complete
            if plan.top:
                possible = bounds.possible & (bounds.first <= plan.top)
                assured = bounds.guaranteed & (bounds.last <= plan.top)
        else:
            positions = ties = np.full(len(eligible), not unbounded)
            if plan.top:
                possible = assured = np.zeros(len(eligible), dtype=bool)
                possible[order] = True
    if unbounded:
        # A window may displace a game, or a grouping key itself may be
        # unknown. Addition-only alternatives cannot establish those claims.
        sample_fixed[:] = False
        eligible[:] = False
        for flag in changed.values():
            flag[:] = True
        possible = np.ones(len(eligible), dtype=bool)
        assured = np.zeros(len(eligible), dtype=bool)
    members = possible == assured
    outside = possible.copy()
    outside[order] = False
    candidates = np.flatnonzero(outside) if not unbounded else np.array([], dtype=int)
    additions = None if unbounded else len(candidates)
    ranges, rate_ranges = {}, {}
    if not unbounded and len(samples.group) > len(eligible):
        for k, flags in changed.items():
            if flags[order].any():
                ranges[k] = _limits(samples, values[k])
            # A rate can be identical across histories even when the counts
            # differ. Keep the proof for each input independent of the ratio.
            spec = MEASURES[k]
            if spec.calculation == "rate":
                pair = (
                    (samples.totals["wl"], samples.games)
                    if spec.metric == "win_pct"
                    else shooting_basis(samples.totals, spec.metric)
                )
                if any(samples.changed(part)[order].any() for part in pair):
                    rate_ranges[k] = tuple(_limits(samples, part) for part in pair)

    membership_complete = not unbounded and bool(members.all())
    rank_complete = (
        None
        if not plan.rank_by
        else (membership_complete and bool(positions[order].all() and ties[order].all()))
    )
    complete = (
        membership_complete
        and rank_complete is not False
        and not any(mask[order].any() for mask in changed.values())
    )
    return Assessment(
        sample_fixed=sample_fixed,
        changed=changed,
        eligibility_fixed=eligible,
        membership_fixed=members,
        position_fixed=positions,
        ties_fixed=ties,
        additions=additions,
        membership_complete=membership_complete,
        rank_complete=rank_complete,
        complete=complete,
        bounds=bounds,
        ranges=ranges,
        rate_ranges=rate_ranges,
        candidates=candidates,
    )


def possible_entrants(request, assessment, keys, matched, possible):
    """Compact examples outside the verified list, never added to the result rows."""
    from nbatools.engine.player_games import LABEL_FIELDS

    if not len(assessment.candidates):
        return ()
    names = []
    for i in assessment.candidates[:3]:
        key = keys.iloc[i]
        # Look up the label on a record in this group. A franchise can
        # change abbreviation across seasons without changing its ID.
        for source in (matched, possible):
            if source is None:
                continue
            subset = source
            for column in keys:
                subset = subset.loc[subset[column] == key[column]]
                if subset.empty:
                    break
            if not subset.empty:
                row = subset.iloc[0]
                names.append(
                    " · ".join(
                        str(row[LABEL_FIELDS.get(name, column)])
                        for name, column in zip(request.groups, keys, strict=True)
                    )
                )
                break
    return tuple(names)


def possible_additions(entrants, count):
    rest = count - len(entrants) if count is not None else 0
    more = f" and {rest} more" if rest else ""
    return Note(
        "possible_additions",
        f"Possible additions include {', '.join(entrants)}{more}.",
        count=count,
    )


def explain_certainty(request, plan, selection, assessment, order, extra, entrants):
    if assessment.complete and selection.unresolved is not None:
        selection.note(
            Note(
                "rows_settled",
                "Unresolved games cannot change the requested rows. "
                "Sample counts cover verified games only.",
            )
        )
    if assessment.rank_complete is False:
        scope = rank_scope(plan.top)
        direction = "lowest" if request.rank == "asc" else "highest"
        label = MEASURES[plan.rank_by].label
        if len(order):
            selection.note(
                Note(
                    "provisional_rank",
                    f"Showing {scope} by {label} ({direction} first) from verified games only, "
                    "including ties. Provisional positions or ties may change.",
                )
            )
        else:
            selection.note(Note("no_positions", f"No verified positions for {scope} by {label}."))
    if not assessment.membership_complete:
        if not plan.top:
            selection.note(Note("changing_membership", "The list of qualifying groups can change."))
        elif len(order):
            confirmed = int(assessment.membership_fixed[order].sum())
            noun = request.subject + "s" if len(request.groups) == 1 else "groups"
            selection.note(
                Note(
                    "top_membership",
                    f"Top {plan.top} membership is secure for {confirmed} of {len(order)} {noun}.",
                    count=confirmed,
                )
            )
        if entrants:
            selection.note(possible_additions(entrants, assessment.additions))
    if not assessment.complete and any(v[order].any() for v in assessment.changed.values()):
        selection.note(Note("verified_values", "Uncertain values use verified games only."))
    if extra:
        basis = " in verified games" if assessment.rank_complete is False else ""
        selection.note(
            Note(
                "cutoff_ties" if not basis else "verified_ties",
                f"Additional rows tied at the rank cutoff{basis}: {extra}.",
                count=extra,
            )
        )


def summarize(request, plan, season, selection, matched, dims, *, drill, group_slice, game_slice):
    from nbatools.engine.player_games import _labels, _row

    columns = tuple(MEASURES[key] for key in plan.measures)
    game_keys = (request.subject, "game")
    selected = Stage(
        "selected",
        "box_scores",
        game_keys,
        len(matched),
        not selection.uncertain and selection.unresolved is None,
    )
    if request.subject == "player" and any(
        t.column in ("total_minutes", "avg_minutes") for t in plan.having
    ):
        matched = qualification_clocks(matched)
        selection.unresolved = qualification_clocks(selection.unresolved)
    rows = eligible_rows(request, matched, selection)
    remaining_query_work()
    if len(rows) > 1_000_000:
        raise UnsupportedOperation("Select fewer seasons to summarize at most one million games.")
    fields = list(dims.values())
    if rows.empty:
        empty = np.array([], dtype=int)
        batch = Batch(empty, empty, empty)
    else:
        batch = Batch.grouped(rows, fields)
    size = len(batch.starts)
    if size > 100000:
        raise UnsupportedOperation("Choose fewer seasons or grouping keys (100,000 groups).")
    keys = rows[fields].iloc[batch.index[batch.starts]].reset_index(drop=True)
    inputs = {k for spec in columns for k in spec.inputs}
    inputs.update(k for k in credit_limits("minutes") if k in rows)
    totals = totals_for(batch, rows, sorted(inputs - {"wl"}))
    if "wl" in inputs:
        totals["wl"] = batch.outcomes(rows)[0]
    samples = possible_samples(request, matched, selection, keys, batch.lengths, totals)
    values, missing = calculate(samples, columns)
    may, must = filter_groups(plan, values, missing, samples)
    eligible = np.flatnonzero(must[:size])
    explain_inputs(selection, plan, columns, values, missing, may, must, size, eligible)
    qualified = rows if len(eligible) == size else batch.covered(rows, eligible)
    within = [dims[k] for k in plan.within]
    order, ranks, ties, extra = verified_order(
        request, plan, rows, batch, eligible, keys[within], values.get(plan.rank_by)
    )
    proof = assess(
        request, plan, samples, values, missing, may, must, within, order, selection.uncertain
    )
    # Legacy limits are display caps. Preserve the full result's evidence,
    # but assess the *whole* requested prefix once, before paging or inspection.
    cap = None if request.include_ties else request.limit
    prefix = order[:cap]
    display_complete = proof.complete
    if cap and len(prefix) == cap and plan.rank_by and not within:
        display_complete = bool(
            proof.membership_fixed[prefix].all()
            and proof.position_fixed[prefix].all()
            and proof.ties_fixed[prefix].all()
            and not any(flags[prefix].any() for flags in proof.changed.values())
        )
    population_note = None
    if (plan.top or request.limit) and display_complete and not proof.eligibility_fixed.all():
        population_note = Note(
            "wider_qualification",
            "Qualification can change outside this ranking. "
            "Population and sample counts use verified games only.",
        )
    if display_complete and not proof.complete:
        entrants = ()
        population_note = population_note or Note(
            "wider_order",
            "Positions or values outside the display limit can change. "
            "Population and sample counts use verified games only.",
        )
    else:
        entrants = possible_entrants(request, proof, samples.keys, matched, selection.unresolved)
        explain_certainty(request, plan, selection, proof, order, extra, entrants)
    group_count = len(order)
    order = prefix
    if drill is not None:
        order = order[drill : drill + 1]
    elif group_slice:
        order = order[group_slice]
    if len(order) > 5000:
        raise UnsupportedOperation("Choose a display limit or page these groups.")
    legacy = not isinstance(request, AnalysisRequest)
    alternatives = np.bincount(samples.group, minlength=len(samples.keys))
    result = []
    for idx in order:
        remaining_query_work()
        group = rows.iloc[batch.positions(idx)]
        base = _row(request, _labels(dims, group), group, None)
        rank = number(ranks.get(idx))
        evidence = proof.evidence(
            idx,
            int(rank) if rank is not None else None,
            int(ties[idx]) if rank is not None else None,
        )
        # Older clients consume the numerical order of the verified rows.
        # Only a fixed position and tie count are conclusive on either route.
        final = legacy or (evidence.position_complete and evidence.ties_complete)
        tied = evidence.verified_tied if final else None
        details = vars(
            replace(
                base,
                club=None if selection.uncertain or alternatives[idx] != 1 else base.club,
                value=drill_games(request, group, game_slice) if drill is not None else base.value,
                rank=evidence.verified_rank if final else None,
                tied=tied if plan.rank_by and not legacy else tied or 1,
            )
        )
        if legacy:
            result.append(RankedRow(**details, evidence=evidence))
            continue
        result.append(
            StatRow(
                **details,
                values={k: number(v[idx]) for k, v in values.items()},
                missing=tuple(k for k, v in missing.items() if v[idx]),
                rate_inputs={
                    spec.id: (base.sample.wins, base.sample.wins + base.sample.losses)
                    if spec.metric == "win_pct"
                    else shooting_basis(base.sample.totals, spec.metric)
                    for spec in columns
                    if spec.calculation == "rate"
                },
                evidence=evidence,
            )
        )
    if drill is not None:
        if not result:
            raise MissingGroup("No such group")
        result = explain(request, result, qualified, selection.players)
    all_sample = sample(matched, request.metric)
    bounded = not selection.uncertain
    measured = (
        bounded
        and size == len(samples.keys)
        and not any(mask.any() for mask in [*missing.values(), *proof.changed.values()])
    )
    stages = [
        selected,
        Stage(
            "eligible",
            selected.name,
            game_keys,
            len(rows),
            bounded and bool(proof.sample_fixed.all()),
        ),
        Stage("summaries", "eligible", request.groups, size, measured),
        Stage(
            "qualified",
            "summaries",
            request.groups,
            len(eligible),
            bounded and bool(proof.eligibility_fixed.all()),
        ),
    ]
    if plan.rank_by:
        stages.append(
            Stage("ranked", "qualified", request.groups, group_count, proof.rank_complete)
        )
    details = (
        {}
        if legacy
        else dict(
            qualified_group_count=len(eligible),
            extra_ties=extra,
            columns=columns,
            stages=tuple(stages),
        )
    )
    if request.include_ties:
        details["qualified_group_count"] = len(eligible)
    result_type = RankedResult if legacy else StatResult
    return result_type(
        request,
        season.generation,
        season.cutoff,
        all_sample,
        all_sample if qualified is matched else sample(qualified, request.metric),
        group_count,
        tuple(result),
        tuple(selection.notes),
        selection.excluded,
        proof.complete,
        context_only=bool(selection.no_roster and matched.empty),
        **details,
        membership_complete=proof.membership_complete,
        selection_count=selection.selection_count,
        sample_clubs=sample_clubs(request, qualified)
        if not selection.uncertain and proof.complete and not np.any(alternatives != 1)
        else None,
        group_club=named_club(request, qualified, group_count)
        if not selection.uncertain and proof.complete and not np.any(alternatives != 1)
        else None,
        rank_complete=proof.rank_complete,
        additional_possible_groups=proof.additions,
        possible_entrants=entrants,
        display_complete=display_complete,
        population_note=population_note,
    )


def event_ranks(request, rows, matched, optional):
    """Bound totals of single-game events outside the stat-line catalogue.

    Each disputed player-game adds at most one and cannot undo a verified
    credit. Compare *all* subjects, including those below the appearance
    floor, before reading the requested page. No change to the numerical
    order, eligibility, result completeness, drills or available games.
    """
    import pandas as pd

    from nbatools.engine.models import Last
    from nbatools.engine.uncertainty import Samples
    from nbatools.statistics.box_scores import double_digit_event

    if (
        not rows
        or request.metric not in ("double_double", "triple_double")
        or not request.rank
        or request.calculation != "total"
        or request.subject != "player"
        or request.groups != ("player",)
        or request.basis != "game"
        or request.period
        or request.sequence
        or request.split_by_player
        or request.min_attempts
        or any(isinstance(step, Last) for step in request.steps)
        or len(matched) + len(optional) > 1_000_000
    ):
        return rows

    remaining_query_work()
    keys = ["player_id", "game_id"]
    ids = pd.concat([matched[keys], optional[keys]], ignore_index=True)
    if ids.isna().any().any() or ids.duplicated().any():
        return rows
    player, names = pd.factorize(ids.player_id)
    n = len(names)
    main = player[: len(matched)]
    credits = matched[request.metric].to_numpy(dtype=int)
    low = np.bincount(main, weights=credits, minlength=n)
    event = double_digit_event(optional, request.metric)

    def additions(unknown):
        return np.bincount(
            player[len(matched) :], weights=event.fillna(unknown).to_numpy(dtype=int), minlength=n
        )

    high = low + additions(True)
    games = np.bincount(main, minlength=n)
    maximum = np.bincount(player, minlength=n)
    # The endpoints suffice for competition ranks and the end of a tie.
    # A newcomer may stay outside the field. To enter, they must play
    # enough games. Even taking every possible non-event first, qualifying
    # may force some events. An unknown credit counts as optional at both
    # endpoints. Already qualified players keep their exact verified low.
    necessary = np.maximum(0, request.minimum - (maximum - additions(False)))
    field = Samples(
        keys=pd.DataFrame({"player_id": names}),
        group=np.tile(np.arange(n), 2),
        games=np.concatenate([games, maximum]),
        totals={},
        joint=[],
    )
    scores = np.concatenate([low + necessary, high])
    bounds = possible_ranks(
        field,
        (),
        scores if request.rank == "asc" else -scores,
        np.zeros(len(scores), dtype=bool),
        np.tile(maximum >= request.minimum, 2),
        field.games >= request.minimum,
    )
    remaining_query_work()
    result = []
    for row in rows:
        i = names.get_loc(row.player_id)
        first, last = int(bounds.first[i]), int(bounds.last[i])
        if not (row.rank and first <= row.rank <= last and row.answer_value == low[i]):
            return rows
        ranges = {} if high[i] == low[i] else {"primary": (int(low[i]), int(high[i]))}
        evidence = RowEvidence(
            sample_complete=bool(games[i] == maximum[i]),
            uncertain_measures=tuple(ranges),
            value_ranges=ranges,
            eligibility_complete=bool(bounds.guaranteed[i]),
            membership_complete=not request.include_ties or last <= request.limit,
            position_complete=bool(bounds.position_complete[i]),
            ties_complete=bool(bounds.ties_complete[i]),
            rank_range=(first, last) if first != last else None,
            verified_rank=row.rank,
            verified_tied=row.tied,
        )
        result.append(RankedRow(**vars(row), evidence=evidence))
    return result
