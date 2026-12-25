"""One pinned, resource-bounded evaluation. No stage consumes a displayed page."""

from collections import Counter
from dataclasses import dataclass

from nbatools.data.period_samples import PeriodCache, PeriodLimit
from nbatools.data.research import GAME_CONTEXT
from nbatools.deadlines import remaining_query_work
from nbatools.engine import player_games
from nbatools.engine.models import Context
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study.games import game_table, source_fields
from nbatools.engine.study.match import compare, derive
from nbatools.engine.study.models import Derive, Games, Match, Ratings, StudyRequest
from nbatools.engine.study.schema import compile_stages
from nbatools.engine.study.table import Table, finish, guard


@dataclass
class Study:
    request: StudyRequest
    tables: dict[str, Table]
    cutoffs: dict


def _read_key(request):
    # A physical site or calendar value only selects rows in game_table.
    # Complementary samples (e.g. pre/post break) share a single verified
    # read. Retain the fields, order, scope and every other predicate.
    values = {
        i: {"value"}
        for i, s in enumerate(request.steps)
        if isinstance(s, Context) and s.field in GAME_CONTEXT
    }
    return request.model_dump_json(exclude={"steps": values} if values else None)


def evaluate(request: StudyRequest, *, inspect=False) -> Study:
    shapes = compile_stages(request)
    tables = {}
    cutoffs = {}
    reads = Counter()
    fields = {}
    for stage in request.stages:
        if isinstance(stage, Games):
            key = _read_key(stage.read_request())
            reads[key] += 1
            fields.setdefault(key, set()).update(source_fields(stage))
    # A comparison can pair a boundary-limited sample with a plain
    # baseline that contains the same game. Keep the decision identity
    # on both sides, including any intervening summaries or formulas.
    linked = any(isinstance(s, Games) and s.boundary for s in request.stages)
    # Reuse shared evidence for repeated selections (e.g. adjacent team spells).
    # Only retain frames between their first and last use.
    cache = {}
    periods = PeriodCache()
    work = 0
    cells = 0
    parents = {name for shape in shapes.values() for name in shape.parents}
    for stage in request.stages:
        remaining_query_work()
        shape = shapes[stage.name]
        if isinstance(stage, Games):
            req = stage.read_request()
            key = _read_key(req)
            if key not in cache:
                extras = {"period_cache": periods} if req.period else {}
                if req.basis in {"clutch", "shots"} and inspect:
                    extras["action_detail"] = True
                cache[key] = player_games.read_games(req, fields[key], **extras)
            elif req.period:
                # Reusing input does not eliminate the second stage's own
                # selections or the records kept for its inspection.
                try:
                    periods.reserve(len(cache[key].season.rows))
                except PeriodLimit as exc:
                    raise UnsupportedOperation(str(exc)) from exc
            source = cache[key]
            cutoffs[stage.name] = source.season.cutoff
            work += len(source.season.rows)
            guard(work, 2_000_000, "source records across samples")
            table = game_table(stage, shape, source, tables, inspect, linked=linked)
            if stage.boundary:
                from nbatools.engine.study.bindings import boundary_context

                boundary_context(table, stage.boundary, tables[stage.boundary.stage])
            reads[key] -= 1
            if not reads[key]:
                del cache[key]
            del source
        elif isinstance(stage, Match):
            table = compare(stage, shape, tables)
        elif isinstance(stage, Derive):
            table = derive(stage, shape, tables[stage.source])
        elif isinstance(stage, Ratings):
            from nbatools.engine.study.ratings import rating_table

            table, cutoffs[stage.name] = rating_table(stage, shape)
        else:
            from nbatools.engine.study.summary import aggregate

            table = aggregate(stage, shape, tables[stage.source])
        if shape.parents:
            for name in shape.parents:
                for key, omitted in tables[name].omitted.items():
                    table.omitted.setdefault(key, {}).update(omitted)
                    if key not in table.keys or table.keys[key].isin(omitted).any():
                        table.open_keys = True
                    table.note(f"Some {key} histories in {name} could not be resolved.")
            table.rating_date = max(
                (tables[p].rating_date for p in shape.parents if tables[p].rating_date),
                default=None,
            )
        room = 5_000_000 - cells
        guard(len(table.samples.group) * len(shape.columns), room, "intermediate cells")
        tables[stage.name] = finish(
            stage, table, dependent_budget=room if stage.name in parents else 0
        )
        if stage.rank and stage.rank.focus_id is not None:
            # Preserve peer ranks, ties, eligibility and uncertainty. Only the
            # final display and its drill ordinals narrow to this participant.
            (key,) = set(shape.keys) - set(stage.rank.within)
            keep = table.keys[key].eq(stage.rank.focus_id).to_numpy()
            table.note(f"Showing one {key} after ranking {len(table.order)} qualifying groups.")
            table.order = table.order[keep[table.order]]
        cells += len(table.samples.group) * len(shape.columns)
        remaining_query_work()
    return Study(request, tables, cutoffs)
