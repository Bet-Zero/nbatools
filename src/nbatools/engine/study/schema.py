"""Resolve keys, units and dependencies without any data access."""

from dataclasses import dataclass
from typing import get_args

from nbatools.data.period_samples import FAMILIES
from nbatools.engine.court import PasserEvidenceError, action_metrics, linked_makes, validate_basis
from nbatools.engine.models import (
    BoxMetric,
    Group,
    Last,
    PlayerGameRequest,
    Presence,
    Shooting,
    Threshold,
    walk_conditions,
)
from nbatools.engine.study.models import Derive, Games, Match, Ratings, Source, Summary
from nbatools.statistics.studies import (
    DATES,
    GAME_MEASURES,
    SCORE_STATES,
    Column,
    check_test,
    formula_column,
    game_column,
)

RANGE_METRICS = {
    *get_args(BoxMetric),
    *get_args(Shooting),
    "rest",
    "rest_advantage",
    "age",
    "margin",
    "final_margin",
    "final_abs_margin",
    "game_pts",
    "final_team_pts",
    "final_opp_pts",
    "overtimes",
    "team_pts",
    "opp_pts",
    "gap",
}
GAME_KEYS = {
    "period",
    "period_result",
    "passer",
    "season",
    "player",
    "opponent",
    "team",
    "game",
    "venue",
    "outcome",
    "month",
    "arena",
    "weekday",
    "calendar_day",
    "calendar_month",
    "day_type",
    "cup_stage",
    "previous_result",
    "previous_venue",
    "all_star",
    "decade",
}
SIDES = {"team", "opponent"}


@dataclass
class Shape:
    keys: tuple[str, ...]
    columns: dict[str, Column]
    parents: tuple[str, ...] = ()


def _unique(keys):
    if len(set(keys)) != len(keys):
        raise ValueError("Repeated grouping key, measure or name")


def _set_binding(stage, binding, parent):
    fields = binding.on
    _unique(list(fields.values()))
    if set(fields.values()) != set(parent.keys) or not set(fields) <= GAME_KEYS:
        raise ValueError("Match all keys of the earlier set")
    if set(fields) & {"period", "period_result"} and not stage.period:
        raise ValueError("A period key needs period facts in both samples")
    if "player" in fields and stage.subject != "player":
        raise ValueError("Player membership needs player appearances")
    if "passer" in fields and "passer" not in stage.groups:
        raise ValueError("Match a credited passer from a shot sample grouped by passer")
    for src, dst in fields.items():
        if src != dst and {src, dst} not in (SIDES, {"player", "passer"}):
            raise ValueError("Match corresponding identities and periods")


def _record_scope(stage, req):
    w = stage.window
    if stage.shots and stage.basis != "shots":
        raise ValueError("Choose shot evidence to apply shot filters")
    if stage.basis != "game":
        steps = stage.steps + (w.after if w else ())
        validate_basis(req, list(walk_conditions(steps)), None)
        if stage.opposed or w and (w.reset == "career" or w.mode.endswith("_move")):
            raise ValueError(
                "Select meetings or career changes on full games before matching actions"
            )
        if "passer" in req.sample_keys:
            if (
                "passer" not in stage.groups
                or "passer" in stage.subtotals
                or w
                or any(isinstance(step, Last) for step in steps)
                or "avg_gap" in stage.measures
                or any(b.stat == "gap" for b in stage.bands)
                or any("passer" not in rule.by for rule in stage.minimums)
            ):
                raise ValueError(
                    "Keep each passer separate in groups and minimums without a game clock"
                )
        allowed = action_metrics(req)
        needed = {GAME_MEASURES[m].metric for m in stage.measures}
        needed.update(b.stat for b in stage.bands)
        needed.update(rule.stat for rule in stage.minimums if rule.stat != "games")
        if needed - (allowed | {"win_pct", "gap"}):
            if linked_makes(req):
                raise PasserEvidenceError
            raise ValueError("Choose only measures and minimums supplied by these credited actions")
        return
    if not stage.period:
        if any(
            b.stat
            in {"final_margin", "final_abs_margin", "game_pts", "final_team_pts", "final_opp_pts"}
            for b in stage.bands
        ):
            raise ValueError("Use the game box for full-game ranges or choose a period")
        return
    if w and (w.reset == "career" or w.mode.endswith("_move")):
        raise ValueError(
            "Establish career starts and team changes on full games before selecting periods"
        )
    steps = stage.steps + (w.after if w else ())
    for condition in walk_conditions(steps):
        if isinstance(condition, Presence):
            raise ValueError("Select full-game presence in a prior games step and match game IDs")
        if isinstance(condition, Threshold) and condition.stat in {
            "pace",
            "off_rating",
            "def_rating",
            "net_rating",
            "clutch_events",
        }:
            raise ValueError("Period boxes do not establish possession rates or clutch events")
    if stage.period in FAMILIES:
        if "period" not in stage.groups or "period" in stage.subtotals:
            raise ValueError("Keep the period key when comparing quarters or halves")
        if any("period" not in rule.by for rule in stage.minimums):
            raise ValueError("Apply each minimum separately by period")
        if (
            stage.opposed
            or w
            or any(isinstance(step, Last) for step in steps)
            or any(b.stat == "gap" for b in stage.bands)
            or "avg_gap" in stage.measures
        ):
            raise ValueError("Choose one period per sample for a clock or opposing appearances")


def _games(stage, previous):
    req = stage.selection()
    _record_scope(stage, req)
    keys = stage.keys
    _unique(keys)
    _unique(stage.measures)
    if stage.opposed and (len(stage.player_ids or ()) != 2 or stage.subject != "player"):
        raise ValueError("Select two players on opposing teams")
    if any(
        b.id
        in {*get_args(Group), "window", "move", "stretch", "rank", "percentile", "equal", "ties"}
        or b.stat not in RANGE_METRICS
        or sorted(set(b.cuts)) != list(b.cuts)
        for b in stage.bands
    ):
        raise ValueError("Specify increasing numeric breaks and distinct range names")
    if stage.subject == "team" and any(b.stat == "age" for b in stage.bands):
        raise ValueError("Age requires player appearances")
    if stage.grid and not (stage.bands or {"outcome", "venue", "period_result"} & set(keys)):
        raise ValueError("Choose ranges, outcome or venue for a grid")
    if stage.grid and stage.rank:
        raise ValueError("Rank observed groups separately from empty grid cells")
    if stage.subtotals:
        _unique(stage.subtotals)
        if not set(stage.subtotals) < set(keys) or stage.subject in stage.subtotals:
            raise ValueError("Choose non-subject keys to total across")
        if stage.rank and not set(stage.subtotals) <= set(stage.rank.within):
            raise ValueError("Keep subtotals separate in a ranking")
    parents = []
    for binding in (stage.member, stage.boundary):
        if not binding:
            continue
        parent = previous[binding.stage]
        _set_binding(stage, binding, parent)
        parents.append(binding.stage)
    if (
        stage.boundary
        and previous[stage.boundary.stage].columns[stage.boundary.column].dimension != "date"
    ):
        raise ValueError("A time boundary needs a game date")
    w = stage.window
    if (w or stage.member or stage.boundary or stage.opposed) and any(
        isinstance(s, Last) for s in stage.steps
    ):
        raise ValueError("Use a named window after matching")
    if w:
        # Reuse the depth and cost checks for the entire ordered condition tree.
        req.__class__.model_validate(req.model_dump() | {"steps": req.steps + w.after})
        if (
            w.clock == "team"
            and stage.subject == "player"
            and len(stage.team_ids or ()) != 1
            and "team" not in keys
        ):
            raise ValueError("Choose one team or group by team for a team-game clock")
        if w.reset == "season" and "season" not in keys:
            raise ValueError("Group by season when resetting each season")
        if stage.subject == "team" and (
            w.reset == "career" or w.min_age or w.max_age or w.mode.endswith("_move")
        ):
            raise ValueError("Use player appearances for age, career or team changes")
        if w.reset == "career" or w.mode.endswith("_move"):
            if (
                stage.steps
                or stage.team_ids
                or stage.opponent_ids
                or stage.game_ids
                or (stage.member or stage.boundary or stage.opposed)
            ):
                raise ValueError("Keep the history intact. Apply conditions after the window")
        if w.reset == "career" and (stage.start_date or stage.season_type != "Regular Season"):
            raise ValueError("Start with a full regular season at or before debut")
        if w.mode.endswith("_move") and ("team" in keys or w.max_gap):
            raise ValueError("Team changes already separate the two team spells")
        if stage.subtotals and set(stage.subtotals) & {"window", "move", "stretch"}:
            raise ValueError("Keep distinct windows separate")
        if w.max_gap and w.mode in ("first", "last"):
            keys = keys + ("stretch",)
    columns = {"games": game_column(GAME_MEASURES["games"], stage.period, stage.basis)}
    for name in stage.measures:
        spec = GAME_MEASURES[name]
        if stage.subject not in spec.subjects:
            raise ValueError("Check the subject of this measure")
        if spec.basis in {"shots", "clutch"} and stage.basis != spec.basis:
            raise ValueError("Select the matching action evidence for this measure")
        if spec.basis == "period" and not stage.period:
            raise ValueError("Select a period to use this measure")
        columns[name] = game_column(spec, stage.period, stage.basis)
    if stage.score_fields:
        if (
            not {stage.subject, "game"} <= set(stage.groups)
            or stage.period
            or stage.basis != "game"
            or stage.opposed
            or stage.window
            or stage.subtotals
            or stage.grid
        ):
            raise ValueError("Test a score condition separately on each subject and game")
        for key in stage.score_fields:
            columns[key] = Column(SCORE_STATES[key], "PTS", "PTS", 0, "Team margin in this game")
    if stage.rank_age_days:
        # The completed-year value is still useful for display. Resolve
        # ties within a year only where the birth date and game are unique.
        columns["age_days"] = Column(
            "Age on game date", "days", "age_days", 0, "Days since the verified date of birth"
        )
    if "avg_gap" in columns:
        columns["intervals"] = Column("Games with a predecessor", "intervals", "intervals", 0)
    for date in sorted(DATES):
        columns[date] = Column(date.replace("_", " ").title(), "date", "date", 0)
    if w:
        columns["slots"] = Column("Clock positions", "positions", "positions", 0)
    return Shape(keys, columns, tuple(dict.fromkeys(parents)))


def _aggregate(metric, source):
    op, key = metric.op, metric.column
    if (key is None) != (op == "count"):
        raise ValueError("Choose a column except for a count of rows")
    if metric.weight and op != "mean":
        raise ValueError("Weight only a mean")
    if op == "count":
        return Column(metric.id, "rows", "rows", 0, "Count of matching rows")
    if op == "distinct":
        if key not in source.keys:
            raise ValueError("Count distinct values of a prior key")
        return Column(metric.id, key + "s", "distinct:" + key, 0, "Distinct " + key)
    input_col = source.columns[key]
    if input_col.dimension == "date" and op not in ("min", "max"):
        raise ValueError("Take the first or last date")
    if op == "sum" and (
        input_col.unit in {"fraction", "relative change", "ratio"} or "/" in input_col.unit
    ):
        raise ValueError("Sum counts, or pool the numerator and denominator first")
    if metric.weight:
        _weight(source, metric.weight)
    if op == "mean" and input_col.unit == "fraction" and not metric.weight:
        raise ValueError("Specify the weighting for a mean of rates")
    detail = f"{op} of {key}" + (f" weighted by {metric.weight}" if metric.weight else "")
    return Column(
        metric.id,
        input_col.unit,
        input_col.dimension,
        0 if input_col.unit == "date" else max(input_col.precision, 2),
        detail,
        metric.weight,
    )


def _weight(table, weight):
    if weight != "equal" and table.columns[weight].unit in {"date", "fraction", "relative change"}:
        raise ValueError("Choose equal weights or a positive volume")


def _shape(stage, previous):
    if isinstance(stage, Games):
        return _games(stage, previous)
    if isinstance(stage, Ratings):
        _unique(stage.measures)
        subject = "player" if stage.player_ids is not None else "team"
        if subject == "player" and "pace" in stage.measures:
            raise ValueError("Pace requires team ratings")
        PlayerGameRequest(
            season=stage.season,
            season_type=stage.season_type,
            end_season=stage.end_season,
            player_ids=stage.player_ids,
            subject=subject,
            metric="pts",
            calculation="count",
        )
        return Shape(
            ("season", subject),
            {
                k: Column(
                    k.replace("_", " ").title(),
                    "possessions/48" if k == "pace" else "PTS/100",
                    k,
                    1,
                    f"NBA full-season {subject} rating at source precision",
                )
                for k in stage.measures
            },
        )
    if isinstance(stage, Match):
        left, right = previous[stage.left], previous[stage.right]
        _unique(stage.on)
        if (
            stage.left == stage.right
            or set(stage.on) != set(right.keys)
            or not set(stage.on) <= set(left.keys)
        ):
            raise ValueError("Match the complete right key to corresponding left keys")
        if stage.mode == "pair" and set(stage.on) != set(left.keys):
            raise ValueError("Pair matching needs identical keys. Use a many-to-one benchmark")
        return Shape(
            left.keys,
            {
                f"{name}.{k}": col
                for name in (stage.left, stage.right)
                for k, col in previous[name].columns.items()
            },
            (stage.left, stage.right),
        )
    source = previous[stage.source]
    if isinstance(stage, Derive):
        return Shape(source.keys, dict(source.columns), (stage.source,))
    if isinstance(stage, Summary):
        _unique(stage.by)
        _unique([m.id for m in stage.metrics])
        if stage.count_empty and (
            stage.by or any(m.op not in {"count", "distinct"} for m in stage.metrics)
        ):
            raise ValueError("Counting an empty set requires an ungrouped count or distinct count")
        if any(m.id in {"rank", "ties", "percentile", "equal"} for m in stage.metrics):
            raise ValueError("Give summary columns distinct names")
        if not set(stage.by) <= set(source.keys):
            raise ValueError("Summarize by keys of the earlier stage")
        return Shape(
            stage.by, {m.id: _aggregate(m, source) for m in stage.metrics}, (stage.source,)
        )
    raise ValueError("Unsupported stage")


def compile_stages(request):
    previous = {}
    scans = 0
    for stage in request.stages:
        if stage.name in previous:
            raise ValueError("Name each stage once")
        if isinstance(stage, Source):
            scans += len(stage.years)
        try:
            shape = _shape(stage, previous)
            for f in stage.compute:
                if f.id in {*shape.columns, *shape.keys, "rank", "ties", "percentile", "equal"}:
                    raise ValueError("Give new calculations distinct names")
                shape.columns[f.id] = formula_column(f, shape.columns)
            if set(shape.keys) & set(shape.columns):
                raise ValueError("Keep column and group names distinct")
            for test in stage.having:
                check_test(test, shape.columns)
            if stage.rank:
                r = stage.rank
                _unique(r.within)
                if r.column not in shape.columns or not set(r.within) < set(shape.keys):
                    raise ValueError("Rank a measured column within fewer than all grouping keys")
                if r.focus_id is not None:
                    if (
                        stage is not request.stages[-1]
                        or not isinstance(stage, (Games, Ratings))
                        or r.top
                        or stage.player_ids
                        or isinstance(stage, Games)
                        and (stage.team_ids or stage.subtotals or stage.subject in r.within)
                        or set(shape.keys) - set(r.within) not in ({"player"}, {"team"})
                    ):
                        raise ValueError("Focus one player or team after ranking the full field")
                if r.weight:
                    if not r.percentile:
                        raise ValueError("Weights apply only to percentiles")
                    _weight(shape, r.weight)
                if r.percentile:
                    if "percentile" in shape.columns:
                        raise ValueError("A percentile column already exists")
                    shape.columns["percentile"] = Column(
                        "Percentile",
                        "fraction",
                        "percentile:" + r.column,
                        2,
                        "Worse weight plus half tied weight, divided by total",
                        r.weight or "equal",
                    )
            if len(shape.columns) > 56 or any(len(c) > 96 for c in shape.columns):
                raise ValueError("Use fewer columns or shorter stage names")
            previous[stage.name] = shape
        except KeyError as exc:
            raise ValueError("Use earlier names and defined columns only") from exc
    used = {request.stages[-1].name}
    for name, shape in reversed(previous.items()):
        if name not in used:
            raise ValueError("Connect every stage to the answer")
        used.update(shape.parents)
    if scans > 70:
        raise ValueError("Select at most 70 season and competition slices")
    return previous
