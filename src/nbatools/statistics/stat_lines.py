"""Definitions shared by game summaries, qualification, ranking and the builder."""

from dataclasses import dataclass

from nbatools.statistics.aggregate_metrics import METRIC_DESCRIPTORS

VERSION = "1"


@dataclass(frozen=True)
class Measure:
    id: str
    label: str
    metric: str
    calculation: str
    inputs: tuple[str, ...]
    unit: str
    denominator: str | None = None
    precision: int = 2
    maximum_fraction: float | None = None
    subjects: tuple[str, ...] = ("player", "team")
    basis: str = "game"
    operations: tuple[str, ...] = ("display", "filter", "rank")
    coverage: str = "Verified box scores for the selected games"
    missing: str = "Withhold this value if any required input is missing"


def definitions():
    yield Measure("games", "Games", "pts", "count", (), "games", precision=0)
    for outcome, symbol in (("wins", "W"), ("losses", "L")):
        yield Measure(outcome, outcome.title(), "win_pct", outcome, ("wl",), symbol, precision=0)
    yield Measure(
        "win_pct",
        "Win %",
        "win_pct",
        "rate",
        ("wl",),
        "fraction",
        "wins + losses",
        maximum_fraction=1.0,
    )
    yield Measure(
        "avg_minutes",
        "Minutes played per game",
        "minutes",
        "average",
        ("minutes",),
        "min/G",
        "games",
    )
    yield Measure(
        "total_minutes", "Minutes played · total", "minutes", "total", ("minutes",), "min"
    )
    for metric, label in {
        "pts": "Points",
        "reb": "Rebounds",
        "ast": "Assists",
        "tov": "Turnovers",
        "stl": "Steals",
        "blk": "Blocks",
        "oreb": "Offensive rebounds",
        "dreb": "Defensive rebounds",
        "pf": "Personal fouls",
        "plus_minus": "Plus/minus",
        "fgm": "Field goals made",
        "fga": "Field goal attempts",
        "fg3m": "Threes made",
        "fg3a": "Three-point attempts",
        "ftm": "Free throws made",
        "fta": "Free throw attempts",
    }.items():
        symbol = "±" if metric == "plus_minus" else metric.upper()
        yield Measure(
            "avg_" + metric,
            label + " per game",
            metric,
            "average",
            (metric,),
            symbol + "/G",
            "games",
        )
        yield Measure(
            "total_" + metric,
            "Total " + label.lower(),
            metric,
            "total",
            (metric,),
            symbol,
            precision=0,
        )
    for metric, label in {
        "fta_rate": "FTA / FGA",
        "fg_pct": "FG%",
        "fg3_pct": "3P%",
        "ft_pct": "FT%",
        "efg_pct": "eFG%",
        "ts_pct": "TS%",
    }.items():
        inputs = METRIC_DESCRIPTORS[metric].required_columns
        denominator = "2 × (FGA + 0.44 × FTA)" if metric == "ts_pct" else inputs[-1]
        yield Measure(
            metric,
            label,
            metric,
            "rate",
            inputs,
            "fraction",
            denominator,
            maximum_fraction=None
            if metric == "fta_rate"
            else 1.5
            if metric in ("efg_pct", "ts_pct")
            else 1.0,
        )


MEASURES = {measure.id: measure for measure in definitions()}
