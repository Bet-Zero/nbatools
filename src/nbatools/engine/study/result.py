"""Page a finished stage. An inspection follows its exact unpaged parent links."""

from dataclasses import asdict
from datetime import date, timedelta

import numpy as np
import pandas as pd

from nbatools.data.period_samples import credit_limits
from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import MissingGroup
from nbatools.engine.study.execution import evaluate
from nbatools.engine.study.models import Games, Ratings
from nbatools.engine.study.table import guard
from nbatools.engine.summary import SHOTS, games, number
from nbatools.engine.support import record_observations
from nbatools.statistics.aggregate_metrics import shooting_basis
from nbatools.statistics.studies import STUDY_VERSION


def _number(value, kind=None):
    if pd.isna(value) or (isinstance(value, float) and not np.isfinite(value)):
        return None
    if kind == "date":
        return (date(1970, 1, 1) + timedelta(days=int(value))).isoformat()
    if isinstance(value, (date, np.datetime64)):
        return pd.Timestamp(value).date().isoformat()
    return number(value)


def identity(table, i):
    keys = {k: _number(v) for k, v in table.keys.iloc[i].items()}
    labels = {k: table.labels.get(k, {}).get(v, v) for k, v in keys.items()}
    for k in ("team", "opponent"):
        if k in keys:
            names = table.labels.get(k, {})
            for period in ("season", "game", "month", "decade"):
                item = keys[k], period, keys.get(period)
                if item in names:
                    labels[k] = names[item]
                    break
    return dict(keys=keys, labels=labels)


def _rate_inputs(table, i, cases):
    """Keep an exact numerator or denominator only when its own inputs agree."""
    s = table.samples
    if i >= len(s.games) or not s.games[i] or table.open_keys:
        return {}, {}
    requested = set(table.meta.get("measures", ())) & (SHOTS | {"win_pct"})
    if not requested:
        return {}, {}
    if not len(cases):
        return {}, {}
    ends = [
        {k: s.totals.get(credit_limits(k)[side], v)[cases] for k, v in s.totals.items()}
        for side in (0, 1)
    ]
    out, ranges = {}, {}
    for k in requested:
        pairs = [
            (v["wl"], s.games[cases]) if k == "win_pct" else shooting_basis(v, k) for v in ends
        ]
        observed = []
        bounds = []
        for lo, hi in zip(*pairs, strict=True):
            exact, limits = None, None
            if np.isfinite(lo).all() and np.isfinite(hi).all():
                low, high = lo.min(), hi.max()
                if low == high:
                    exact = _number(low)
                else:
                    limits = [_number(low), _number(high)]
            observed.append(exact)
            bounds.append(limits)
        out[k] = tuple(observed)
        if any(bounds):
            ranges[k] = bounds
    return out, ranges


def _rates(tables, name, i, cases=None):
    t = tables[name]
    if t.open_keys:
        return {}, {}
    if cases is None:
        cases = (
            np.flatnonzero((t.samples.group == i) & t.may)
            if len(t.samples.games) > len(t.keys)
            else [i]
        )
    # A derive stage shares its parent's samples but does not own the
    # measure definitions. Follow its row mapping back to the source.
    if "measures" in t.meta:
        return _rate_inputs(t, i, cases)
    out, ranges = {}, {}
    for parent, indices in t.parents.items():
        if not isinstance(indices, np.ndarray):
            continue
        prefix = parent + "." if len(t.parents) > 1 else ""
        positions = t.parent_cases[parent][cases] if parent in t.parent_cases else cases
        rates, bounds = _rates(tables, parent, indices[i], positions)
        out.update({prefix + k: v for k, v in rates.items()})
        ranges.update({prefix + k: v for k, v in bounds.items()})
    return out, ranges


def _outcomes(table, i, keys):
    """Expose short lists of joint values only for fully enumerated histories.

    Two independently correct ranges need not form a Cartesian product.
    Never imply that interval endpoints are witnessed combinations.
    """
    if i not in table.samples.decisions or table.open_keys or not 1 <= len(keys) <= 8:
        return None
    ids = np.flatnonzero((table.samples.group == i) & table.may)
    if not table.must[ids].all() or any(table.missing[k][ids].any() for k in keys):
        return None
    columns = table.shape.columns
    outcomes = []
    for j in ids:
        point = {k: _number(table.values[k][j], columns[k].unit) for k in keys}
        if point not in outcomes:
            outcomes.append(point)
            if len(outcomes) > 8:
                return None
    return outcomes if len(outcomes) > 1 else None


def render_row(study, name, i):
    table = study.tables[name]
    columns = table.shape.columns
    bounds = table.bounds
    missing = [k for k, v in table.missing.items() if v[i]]
    uncertain = [k for k, v in table.changes.items() if v[i] or table.open_keys]
    values = {
        k: None if k in missing or k in uncertain else _number(v[i], columns[k].unit)
        for k, v in table.values.items()
    }
    numeric = {}
    if uncertain and not table.open_keys:
        cases = (table.samples.group == i) & table.may
        for k in uncertain:
            v = table.values[k][cases]
            if k in table.upper:
                v = np.r_[v, table.upper[k].values[cases]]
            if len(v) and np.isfinite(v).all():
                numeric[k] = [_number(a, columns[k].unit) for a in (v.min(), v.max())]
    evidence = dict(
        eligibility_complete=bool(table.eligible[i]),
        membership_complete=bool(table.assured[i]),
        uncertain_measures=uncertain,
        value_ranges=numeric,
        position_complete=None if not bounds else bool(bounds.position_complete[i]),
        ties_complete=None if not bounds else bool(bounds.ties_complete[i]),
        verified_rank=None if not bounds else int(table.rank[i]),
        verified_tied=None if not bounds else int(table.ties[i]),
        rank_range=None,
    )
    if outcomes := _outcomes(table, i, uncertain):
        evidence["outcomes"] = outcomes
    if bounds and not table.open_ranks and bounds.guaranteed[i] and not bounds.position_complete[i]:
        evidence["rank_range"] = [int(bounds.first[i]), int(bounds.last[i])]
    if bounds and (
        table.open_ranks or (table.bounded_peers is not None and table.bounded_peers[i])
    ):
        if not evidence["position_complete"]:
            evidence["verified_rank"] = None
        if not evidence["ties_complete"]:
            evidence["verified_tied"] = None
    rates, ranges = _rates(study.tables, name, i)
    if ranges and not table.open_keys:
        evidence["rate_ranges"] = ranges
    meta = {
        k: _number(v[i])
        for k, v in table.meta.items()
        if isinstance(v, np.ndarray)
        and i < len(v)
        and not (k.endswith("boundary_date") and (table.open_keys or pd.isna(v[i])))
    }
    # Context fields describe a particular window, never a substitute
    # for a changing date or count in the table.
    for k in uncertain:
        prefix, _, key = k.rpartition(".")
        match = {"slots": "window_size", "first_date": "window_start", "last_date": "window_end"}
        if key in match:
            meta.pop((prefix + "." if prefix else "") + match[key], None)
    return dict(
        **identity(table, i),
        values=values,
        missing=missing,
        evidence=evidence,
        rate_inputs=rates,
        rank=evidence["verified_rank"] if evidence["position_complete"] else None,
        tied=evidence["verified_tied"] if evidence["ties_complete"] else None,
        context=meta,
    )


def _support(study, name, index, start, stop):
    """Visit a contributing source row once per sample even in a diamond of stages."""
    seen = set()
    visited = set()
    records = []
    links = []
    count = 0
    steps = {s.name: s for s in study.request.stages}
    conditional = False
    stack = [(name, index)]
    while stack:
        table_name, i = stack.pop()
        if (table_name, i) in visited:
            continue
        visited.add((table_name, i))
        guard(len(visited), 100_000, "inspection links")
        remaining_query_work()
        table = study.tables[table_name]
        stage = steps[table_name]
        conditional |= i in table.samples.decisions
        if table_name != name and len(links) < 12:
            links.append(dict(stage=table_name, row=render_row(study, table_name, i)))
        if isinstance(stage, Games):
            rows, batch = table.records
            if i >= len(batch.starts):
                continue
            positions = []
            ranges = []
            actions = rows["_actions"] if stage.basis != "game" else None
            for k in batch.positions(i):
                # A move or a rolling window may use one record more than once.
                # Preserve the full role of each record within this named group.
                if (table_name, k) in seen:
                    continue
                seen.add((table_name, k))
                length = len(actions.iloc[k]) if actions is not None else 1
                if count < stop and count + length > start:
                    positions.append(k)
                    ranges.append(slice(max(0, start - count), stop - count))
                count += length
                guard(count, 1_000_000, "supporting records")
            if not positions:
                continue
            frame = rows.iloc[positions]
            inputs = (
                record_observations(stage, frame) if stage.period or actions is not None else None
            )
            for j, (game, (_, r)) in enumerate(zip(games(frame), frame.iterrows(), strict=True)):
                if inputs is not None:
                    game.stats.update(inputs[j])
                refs = []
                for op in ("member", "boundary"):
                    binding = getattr(stage, op)
                    if binding and "_" + op in r and pd.notna(r["_" + op]):
                        parent = binding.stage
                        refs.append(
                            dict(stage=parent, row=render_row(study, parent, int(r["_" + op])))
                        )
                extras = {
                    k: _number(r[k]) for k in ("age", "gap", "ordinal", "birth_date") if k in r
                }
                # Only a one-game group can attribute its calculated tests
                # to the individual record. Preserve unknowns as null.
                if (
                    "game" in stage.by
                    and stage.subject in stage.by
                    and not stage.window
                    and not stage.subtotals
                    and not stage.period
                    and actions is None
                ):
                    tests = [f.id for f in stage.compute if f.op == "count_if"]
                    if tests:
                        row = render_row(study, table_name, i)
                        for key in tests:
                            extras["test_" + key] = (
                                row["values"][key]
                                if row["evidence"]["membership_complete"]
                                else None
                            )
                if actions is None:
                    records.append(
                        dict(stage=table_name, game=asdict(game), context=extras, links=refs)
                    )
                else:
                    # Page the original actions, not a nested, unbounded list per game.
                    # Keep game-level tests separate from each action's own credits.
                    for action in r["_actions"][ranges[j]]:
                        credits = {key: int(action[key]) for key in game.stats if key in action}
                        if "role" in game.stats:
                            credits["role"] = game.stats["role"]
                        records.append(
                            dict(
                                stage=table_name,
                                game=asdict(game) | dict(pts=credits["pts"], stats=credits),
                                action=action,
                                context=extras | {"sample_" + k: v for k, v in inputs[j].items()},
                                links=refs,
                            )
                        )
        elif isinstance(stage, Ratings):
            if start <= count < stop:
                records.append(dict(stage=table_name, rating=render_row(study, table_name, i)))
            count += 1
        else:
            for parent, indices in reversed(table.parents.items()):
                stack.extend((parent, j) for j in reversed(np.atleast_1d(indices[i])))
    scope = (
        "Records show one possible history with disputed appearances left out. "
        "Dates, selected games and eligibility can differ in another history."
        if conditional
        else None
    )
    return dict(
        count=count, records=records, links=links, linked_groups=len(visited) - 1, scope=scope
    )


def _display_order(table, order_by):
    """Permutation of canonical drill ordinals. Sort only disclosed exact values."""
    key = order_by.removeprefix("-")
    scores = table.values[key][table.order].astype(float)
    if order_by.startswith("-"):
        scores = -scores
    if table.open_keys:
        return np.arange(len(table.order))
    unknown = table.missing[key][table.order] | table.changes[key][table.order]
    scores[unknown | ~np.isfinite(scores)] = np.inf
    return np.argsort(scores, kind="stable")


def render(study, *, generation, view=None, offset=0, page_size=20, drill=None, order_by=None):
    name = view or study.request.stages[-1].name
    if name not in study.tables:
        raise MissingGroup("Unknown stage")
    table = study.tables[name]
    stage_info = []
    for stage in study.request.stages:
        t = study.tables[stage.name]
        stage_info.append(
            dict(
                **({"period": stage.period} if isinstance(stage, Games) and stage.period else {}),
                **(
                    {"basis": stage.basis}
                    if isinstance(stage, Games) and stage.basis != "game"
                    else {}
                ),
                name=stage.name,
                kind=stage.kind,
                keys=t.shape.keys,
                parents=t.shape.parents,
                groups=len(t.order),
                inputs=len(t.keys),
                cutoff=study.cutoffs.get(stage.name),
                excluded=t.excluded,
                notes=t.notes,
                **t.coverage,
            )
        )
    if stage_info[-1]["complete"]:
        for earlier in stage_info[:-1]:
            if earlier["excluded"].get("unresolved") or not earlier["complete"]:
                earlier["notes"] = [
                    *earlier["notes"],
                    "Unresolved inputs here cannot change the requested final answer.",
                ]
    stop = offset + page_size
    support = None
    total = len(table.order)
    if drill is not None:
        if drill >= total:
            raise MissingGroup("No group at that position")
        order = table.order[drill : drill + 1]
        support = _support(study, name, order[0], offset, stop)
        more = support["count"] > stop
    else:
        ordinals = _display_order(table, order_by)[offset:stop] if order_by else None
        order = table.order[ordinals] if order_by else table.order[offset:stop]
        more = total > stop
    rows = [render_row(study, name, i) for i in order]
    presentation = {}
    if drill is None and order_by:
        presentation["order_by"] = order_by
        for row, index in zip(rows, ordinals, strict=True):
            row["drill_index"] = int(index)
    if drill is None and (offset or order_by or more):
        stage = next(s for s in study.request.stages if s.name == name)
        if stage.rank and stage.rank.within and table.coverage["complete"]:
            # A short set of peer leaders (e.g. one per quarter) belongs
            # together on every page. Never imply a partial set is all.
            first = table.order[table.rank[table.order] == 1]
            if 0 < len(first) <= 6:
                presentation["leaders"] = [render_row(study, name, i) for i in first]
        elif stage.rank and not stage.rank.within and (offset or order_by or page_size == 1):
            # A sort or later page must never turn its first visible row into a leader.
            presentation["leaders"] = [
                render_row(study, name, i) for i in table.order[:2] if table.rank[i] == 1
            ]
    unmatched = {
        parent: [identity(study.tables[parent], j) for j in ids[:8]]
        for parent, ids in table.meta.get("unmatched", {}).items()
    }
    candidates = np.flatnonzero(table.possible & ~table.visible)
    notes = list(next(s["notes"] for s in stage_info if s["name"] == name))
    for earlier in stage_info:
        if earlier["name"] == name:
            break
        if not earlier["complete"]:
            if table.coverage["complete"]:
                notes.append(f"Unresolved inputs in {earlier['name']} cannot change this result.")
            else:
                notes.append(f"Check {earlier['name']} for unresolved inputs and exclusions.")
    if "games" in table.values and np.any(table.values["games"][table.order] == 1):
        notes.append("Some results use a single game.")
    return dict(
        definition_version=STUDY_VERSION,
        generation=generation,
        cutoff=max(study.cutoffs.values()),
        view=name,
        stages=stage_info,
        group_count=total,
        offset=offset,
        page_size=page_size,
        has_more=more,
        drill=drill,
        support=support,
        notes=notes,
        unmatched=unmatched,
        possible_entrants=[identity(table, j) for j in candidates[:5]],
        withheld=[
            dict(keys={key: int(who)}, labels={key: label})
            for key, omitted in table.omitted.items()
            for who, label in list(omitted.items())[:5]
        ],
        columns={k: asdict(v) for k, v in table.shape.columns.items()},
        rows=rows,
        **presentation,
        **table.coverage,
    )


def study_page(page, generation):
    study = evaluate(page.request, inspect=page.drill is not None)
    return render(
        study,
        generation=generation,
        view=page.view,
        offset=page.offset,
        page_size=page.page_size,
        drill=page.drill,
        order_by=page.order_by,
    )
