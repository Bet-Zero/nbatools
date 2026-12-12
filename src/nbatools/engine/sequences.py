"""Group maximal runs and contiguous windows using the pre-filter chronology."""

from nbatools.deadlines import remaining_query_work
from nbatools.engine.selection import UnsupportedOperation


def sequence_groups(request, rows):
    key = request.subject + "_id"
    if rows.empty:
        return
    # Rows are newest first. A gap means an earlier condition failed, the
    # eligibility of an appearance was unknown, or the run crossed seasons.
    groups = [key]
    if "season" in rows and request.subject == "team":
        groups.append("season")
    by = rows.groupby(groups, sort=False)
    run_start = by["_order"].diff().ne(1)
    work = rows.assign(_run=run_start.groupby([rows[g] for g in groups]).cumsum())
    produced = 0
    for subject, part in work.groupby(key, sort=True):
        remaining_query_work()
        seq = request.sequence
        buckets = part.groupby([*groups[1:], "_run"], sort=False)
        dimensions = {request.subject: int(subject)}
        if seq == "rolling":
            for _, run in buckets:
                for i in range(len(run) - request.width + 1):
                    produced += 1
                    if produced > 3000:
                        raise UnsupportedOperation(
                            "Narrow the date range or subjects for rolling windows."
                        )
                    window = run.iloc[i : i + request.width]
                    yield dict(dimensions, window=str(window.game_id.iloc[0])), window
            continue
        sizes = buckets.size()
        valid = sizes[sizes.ge(request.minimum)]
        if valid.empty:
            continue
        if seq == "longest":
            valid = valid.iloc[[valid.argmax()]]
        if seq == "run_count":
            yield (
                dict(dimensions, runs=len(valid)),
                part.loc[buckets.transform("size").ge(request.minimum)],
            )
            continue
        for index in valid.index:
            run = part.loc[buckets.groups[index]]
            if seq == "current" and run["_order"].iloc[0] != 0:
                continue
            yield dict(dimensions, run=str(run.game_id.iloc[0])), run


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
