"""Game measures and units for the second version of the analysis language."""

from dataclasses import dataclass, replace

from nbatools.statistics.stat_lines import MEASURES, Measure

STUDY_VERSION = "2.1"
DISTRIBUTIONS = {"median", "sd", "interval_mean"}
DATES = {"first_date", "last_date"}
CHECKPOINTS = {"q1": "After Q1", "halftime": "At halftime", "q3": "After Q3"}
SCORE_STATES = {
    "max_lead": "Largest in-game lead",
    "max_deficit": "Largest in-game deficit",
    **{
        f"{point}_{side}": f"{label} · {side}"
        for point, label in CHECKPOINTS.items()
        for side in ("lead", "deficit", "margin")
    },
}


def game_measures():
    yield from MEASURES.values()
    for metric, label, unit, basis in (
        ("clutch_events", "Credited clutch actions", "actions", "clutch"),
        ("assisted_fgm", "Makes with a credited assist", "FGM", "shots"),
        ("assisted_pts", "Points on assisted field goals", "PTS", "shots"),
    ):
        yield Measure(
            f"total_{metric}", label, metric, "total", (metric,), unit, precision=0, basis=basis
        )

    for metric, label in (
        ("game_pts", "Full-game points by the subject"),
        ("final_team_pts", "Final team points"),
        ("final_opp_pts", "Final opponent points"),
        ("final_margin", "Final scoring margin"),
    ):
        for method, prefix in (("average", "avg"), ("total", "total")):
            yield Measure(
                f"{prefix}_{metric}",
                label + (" per game" if prefix == "avg" else " · total"),
                metric,
                method,
                (metric,),
                "PTS/G" if prefix == "avg" else "PTS",
                "games" if prefix == "avg" else None,
                basis="period",
            )
    for outcome in ("wins", "losses", "ties"):
        key = "period_" + outcome
        yield Measure(
            key, "Period " + outcome, key, "total", (key,), "periods", precision=0, basis="period"
        )
    for field, label, unit, subjects in (
        ("team_pts", "Team points in the same games", "PTS", ("player", "team")),
        ("opp_pts", "Opponent points in the same games", "PTS", ("player", "team")),
        ("rest", "Days of rest", "days", ("player", "team")),
        ("rest_advantage", "Rest minus opponent rest", "days", ("player", "team")),
        ("margin", "Scoring margin", "PTS", ("player", "team")),
        ("age", "Age on game date", "years", ("player",)),
    ):
        for method, prefix in (("average", "avg"), ("total", "total")):
            if prefix == "total" and field == "age":
                continue
            yield Measure(
                f"{prefix}_{field}",
                "Average age on game date"
                if field == "age"
                else label + (" per game" if prefix == "avg" else " · total"),
                field,
                method,
                (field,),
                unit + ("/G" if prefix == "avg" and field != "age" else ""),
                "games" if prefix == "avg" else None,
                subjects=subjects,
            )
    yield Measure(
        "avg_gap",
        "Average days since previous game",
        "gap",
        "interval_mean",
        ("gap",),
        "days",
        "intervals",
    )
    for measure in MEASURES.values():
        if measure.calculation != "total" or measure.metric == "minutes":
            continue
        for method, prefix in (("median", "Median"), ("sd", "Population SD")):
            yield replace(
                measure,
                id=f"{method}_{measure.metric}",
                label=prefix + " · " + measure.label.removeprefix("Total "),
                calculation=method,
                precision=2,
                denominator="games" if method == "sd" else None,
            )


GAME_MEASURES = {s.id: s for s in game_measures()}


@dataclass(frozen=True)
class Column:
    """Semantic dimension is finer than the displayed unit, e.g. FG% vs FT%."""

    label: str
    unit: str
    dimension: str
    precision: int = 2
    definition: str | None = None
    denominator: str | None = None


def game_column(spec, period=None, basis="game"):
    dimension = spec.metric if spec.unit == "fraction" else spec.unit
    definition = {
        "median": "Exact middle value, averaging the two central values for an even sample",
        "sd": "Population standard deviation of game values, dividing by games",
        "interval_mean": "Days between selected games, omitting turns without a predecessor",
        "rate": "Ratio of totals on the same games",
        "average": "Sum divided by the count of games in this sample",
        "total": "Sum on these games",
    }.get(spec.calculation, spec.label)
    column = Column(spec.label, spec.unit, dimension, spec.precision, definition, spec.denominator)
    if basis in {"clutch", "shots"}:
        source = "clutch actions" if basis == "clutch" else "selected field goals"
        if spec.id in {"wins", "losses", "win_pct", "games", "avg_gap"}:
            return replace(column, definition=f"Only games with {source}. Outcomes are final.")
        return replace(column, definition=f"From {source}. " + definition)
    if not period:
        return column
    if spec.id == "games":
        return replace(
            column,
            label="Participating games",
            definition=("Games with participation in this period. Combined overtime counts once."),
        )
    if spec.id in {"wins", "losses", "win_pct"}:
        return replace(
            column,
            label="Final game " + spec.label.lower(),
            definition="Final outcome of participating games",
        )
    if spec.id.startswith("period_"):
        return replace(column, definition="Compare both team scores in this period only")
    if spec.basis == "period" or spec.metric in {"rest", "age", "rest_advantage", "gap"}:
        return replace(column, definition="Full-game context for the selected period appearances")
    unit = (
        "Q"
        if period.startswith("Q") or period == "quarters"
        else "half"
        if period != "OT"
        else "OT game"
    )
    per = spec.unit.replace("/G", "/" + unit)
    return replace(
        column,
        label=spec.label.replace("per game", "per " + unit),
        unit=per,
        dimension=per if spec.unit != per else dimension,
        definition="Period box. "
        + definition.replace("count of games", "count of participating games"),
    )


def point_difference(formula, columns):
    """Convert fractions to percentage points once, at the subtraction."""
    if formula.op != "difference":
        return False
    source = next(arg for arg in formula.args if isinstance(arg, str))
    return columns[source].unit in {"fraction", "relative change"}


def _box_sum(a, b):
    """A combined box count has its own unit. Keep per-game and total bases separate."""
    parts = []
    per_game = a.unit.endswith("/G")
    for col in (a, b):
        if col.unit != col.dimension or col.unit.endswith("/G") != per_game:
            return None
        parts.extend(col.unit.removesuffix("/G").strip("()").split("+"))
    order = ("PTS", "REB", "AST", "STL", "BLK")
    if len(set(parts)) != len(parts) or not set(parts) <= set(order):
        return None
    terms = "+".join(k for k in order if k in parts)
    return f"({terms})/G" if per_game else terms


def formula_column(formula, columns):
    """Check dimensions at the exact grain where a formula executes."""
    if formula.op == "count_if":
        for test in formula.tests:
            check_test(test, columns)
        return Column(formula.id, "tests", "tests", 0, "Count of true tests")
    left, right = (columns[arg] if isinstance(arg, str) else None for arg in formula.args)
    if not left and not right:
        raise ValueError("A formula needs at least one measured column")
    a, b = left or right, right or left
    op = formula.op
    if "date" in {a.dimension, b.dimension}:
        raise ValueError("Use dates as boundaries or order them by time")
    like = a.dimension == b.dimension
    desc = f"{op} ({formula.args[0]}, {formula.args[1]})"
    if op == "sum" and not like and (unit := _box_sum(a, b)):
        return Column(formula.id, unit, unit, 2, desc, a.denominator)
    if op in {"sum", "difference", "share", "change"} and not like:
        raise ValueError("Use like units in a difference, change, sum or share")
    if point_difference(formula, columns):
        return Column(formula.id, "percentage points", "pp:" + a.dimension, 2, desc)
    if op == "change":
        return Column(
            formula.id,
            "relative change",
            "change:" + a.dimension,
            2,
            "First minus baseline, divided by baseline",
            str(formula.args[1]),
        )
    if op == "share":
        return Column(formula.id, "fraction", "share:" + a.dimension, 2, desc, str(formula.args[1]))
    if op in {"ratio", "per_minute"}:
        if op == "per_minute" and (
            not right
            or b.unit != "min"
            or not left
            or "/" in a.unit
            or a.unit in {"relative change", "ratio", "fraction", "percentage points"}
        ):
            raise ValueError("Use a total and total minutes for a per-minute rate")
        if not right:
            unit, dimension = a.unit, a.dimension
        elif left and like:
            unit, dimension = "ratio", "ratio:" + a.dimension
        else:
            unit = (a.unit if left else "1") + "/" + b.unit
            dimension = (a.dimension if left else "1") + "/" + b.dimension
        return Column(formula.id, unit, dimension, 4, desc, str(formula.args[1]))
    if op == "product" and a.unit.endswith("/min") and not (left and right):
        # A minutes normalization changes the rate's unit. It is not
        # interchangeable with a per-minute rate for a later subtraction.
        scale = formula.args[1 if left else 0]
        if 1 < scale and int(scale) == scale:
            unit = a.unit.removesuffix("/min") + f"/{int(scale)} min"
            return Column(
                formula.id, unit, unit, 3, desc + f" per {int(scale)} minutes", a.denominator
            )
    if op == "product" and left and right:
        return Column(formula.id, a.unit + " × " + b.unit, a.dimension + "*" + b.dimension, 3, desc)
    return Column(formula.id, a.unit, a.dimension, 3, desc)


def check_test(test, columns):
    column = columns[test.column]
    if column.dimension == "date" and not isinstance(test.value, str):
        raise ValueError("Use a dated sample or another date column")
    if isinstance(test.value, str) and column.dimension != columns[test.value].dimension:
        raise ValueError("Compare the same statistic and unit on both sides")
