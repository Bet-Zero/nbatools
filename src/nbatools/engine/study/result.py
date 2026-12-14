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


def _basis_ranges(samples, i, stat):
    """Bound components in display units, even when totals were not requested."""
    cases = samples.group == i
    if not np.isfinite(samples.games[cases]).all():
        return []
    cases &= samples.games > 0
    ends = []
    for side in (0, 1):
        inputs = {
            k: samples.totals.get(credit_limits(k)[side], v)[cases]
            for k, v in samples.totals.items()
        }
        ends.append(shooting_basis(inputs, stat))
    return [
        [_number(lo.min()), _number(hi.max())]
        if np.isfinite(lo).all() and np.isfinite(hi).all() and lo.min() < hi.max()
        else None
        for lo, hi in zip(*ends, strict=True)
    ]


def _rate_inputs(table, i):
    s = table.samples
    if i >= len(s.games) or not s.games[i]:
        return {}, {}
    totals = {k: _number(v[i]) for k, v in s.totals.items()}
    out, ranges = {}, {}
    requested = set(table.meta.get("measures", ()))
    for k in requested & SHOTS:
        out[k] = shooting_basis(totals, k)
        if k in table.upper and None in out[k]:
            # A disputed denominator need not hide a verified numerator.
            # Keep the point values and the bounds separate.
            inputs = {key: v[i] for key, v in s.totals.items()}
            out[k] = tuple(_number(v) for v in shooting_basis(inputs, k))
            bounds = [] if table.open_keys else _basis_ranges(s, i, k)
            if any(bounds):
                ranges[k] = bounds
    if "win_pct" in requested:
        out["win_pct"] = (totals.get("wl"), int(s.games[i]))
    return out, ranges


def _rates(tables, name, i):
    t = tables[name]
    # A derive stage shares its parent's samples but does not own the
    # measure definitions. Follow its row mapping back to the source.
    if "measures" in t.meta:
        return _rate_inputs(t, i)
    out, ranges = {}, {}
    for parent, indices in t.parents.items():
        if not isinstance(indices, np.ndarray):
            continue
        prefix = parent + "." if len(t.parents) > 1 else ""
        rates, bounds = _rates(tables, parent, indices[i])
        out.update({prefix + k: v for k, v in rates.items()})
        ranges.update({prefix + k: v for k, v in bounds.items()})
    return out, ranges


def _row(study, name, i):
    table = study.tables[name]
    columns = table.shape.columns
    bounds = table.bounds
    missing = [k for k, v in table.missing.items() if v[i]]
    uncertain = [k for k, v in table.changes.items() if v[i] or table.open_keys]
    values = {
        k: None if k in missing else _number(v[i], columns[k].unit) for k, v in table.values.items()
    }
    numeric = {}
    if uncertain and not table.open_keys:
        cases = table.samples.group == i
        for k in uncertain:
            v = table.values[k][cases]
            if k in table.upper:
                v = np.r_[v, table.upper[k].values[cases]]
            if np.isfinite(v).all():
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
    if bounds and not table.open_keys and bounds.guaranteed[i] and not bounds.position_complete[i]:
        evidence["rank_range"] = [int(bounds.first[i]), int(bounds.last[i])]
    if bounds and table.bounded_peers is not None and table.bounded_peers[i]:
        if not evidence["position_complete"]:
            evidence["verified_rank"] = None
        if not evidence["ties_complete"]:
            evidence["verified_tied"] = None
    rates, ranges = _rates(study.tables, name, i)
    if ranges and not table.open_keys:
        evidence["rate_ranges"] = ranges
    meta = {
        k: _number(v[i]) for k, v in table.meta.items() if isinstance(v, np.ndarray) and i < len(v)
    }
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
        if table_name != name and len(links) < 12:
            links.append(dict(stage=table_name, row=_row(study, table_name, i)))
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
                        refs.append(dict(stage=parent, row=_row(study, parent, int(r["_" + op]))))
                extras = {
                    k: _number(r[k]) for k in ("age", "gap", "ordinal", "birth_date") if k in r
                }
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
                records.append(dict(stage=table_name, rating=_row(study, table_name, i)))
            count += 1
        else:
            for parent, indices in reversed(table.parents.items()):
                stack.extend((parent, j) for j in reversed(np.atleast_1d(indices[i])))
    return dict(count=count, records=records, links=links, linked_groups=len(visited) - 1)


def render(study, *, generation, view=None, offset=0, page_size=20, drill=None):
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
        order = table.order[offset:stop]
        more = total > stop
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
        columns={k: asdict(v) for k, v in table.shape.columns.items()},
        rows=[_row(study, name, i) for i in order],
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
    )
