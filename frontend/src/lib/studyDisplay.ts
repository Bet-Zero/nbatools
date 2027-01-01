import { clubSeries } from "./clubSeries";
import { periodDenominator } from "../api/metricTerms";
import { calculatedField } from "./calculatedField";
import { summaryTerms } from "./summaryTerms";
import { cohort, cohortMetric } from "./distinctCount";
import { creditRatio } from "./creditRatio";
import { scopedMeasure } from "./records";
import { studyGameField } from "./studyGameField";
import { shortDate, dateSpan, validDate } from "./displayDates";
import catalog from "../api/statLines.json";
import type { ColumnId } from "../api/search";
import { boxCredits } from "./boxCredits";
import {
  unitBasis,
  gapMagnitude,
  outcomeLabel,
  periodResult,
} from "./quantities";
import type { Identity, StudyResult, StudyRow } from "../api/study";
import { attendanceFor, looseRateBound } from "./missedGames";
import {
  amount,
  basketballNumber,
  signedMetrics,
  signedText,
} from "./resultDisplay";
import { clocks, readable, ratingExpression, shapes } from "./studies";
export function name(row: Identity & Pick<StudyRow, "performance">) {
  return (
    Object.entries(row.labels)
      .map(([key, value]) => {
        if (key === "game") {
          const g = row.performance;
          if (g && g.game_id === row.keys.game && validDate(g.game_date))
            return (
              shortDate(g.game_date) +
              (row.keys.opponent === undefined && row.keys.team === g.team_id
                ? " vs " + g.opponent_team_abbr
                : "")
            );
          if (String(value) === String(row.keys.game)) return "Game";
        }
        if (key === "period_result") return "Period " + value;
        if (key === "outcome" && "period_result" in row.labels)
          return "Final " + value;
        if (key === "passer") return "Passer " + value;
        return value;
      })
      .join(" · ") || "All groups"
  );
}
// Resolve the column at its defining step. A match qualifies a field with
// its source and a derive step can pass a field through unchanged. Only a
// native selection establishes a basketball credit, never the formula ID.
function definition(r: StudyResult, key: string) {
  const owners = key.split(".");
  const id = owners.pop()!;
  const stage = (k: string) => r.request.stages.find((s) => s.name === k);
  let source = stage(owners.at(-1) ?? r.view);
  for (
    let i = 0;
    i < r.request.stages.length &&
    source?.kind === "derive" &&
    !source.compute?.some((f) => f.id === id);
    i++
  )
    source = stage(source.source);
  const formula = source?.compute?.find((f) => f.id === id);
  const game = !formula && source?.kind === "games" ? source : undefined;
  return { owners, id, game, formula, source };
}

// Generated game columns have a fixed meaning only at a game source.
// Summaries can legally call a maximum "games" or "first_date", even
// through a derive or under a match prefix. Those are ordinary outputs.
export function sampleField(r: StudyResult, key: string) {
  if (!/(?:^|\.)(games|slots|first_date|last_date)$/.test(key)) return;
  const { game, id } = definition(r, key);
  if (!game) return;
  const unit = r.columns[key]?.unit;
  if (id === "games") {
    // A legacy row count can stand for games only on the native field
    // with an explicit game dimension. An alias never establishes that.
    const field = r.columns[key];
    return !unit ||
      unit === "games" ||
      (unit === "rows" && field.dimension === "games" && field.precision === 0)
      ? id
      : undefined;
  }
  if (id === "slots")
    return game.window && unit === "positions" ? id : undefined;
  if ((id === "first_date" || id === "last_date") && (!unit || unit === "date"))
    return id;
}

export function studyField(r: StudyResult, key: string) {
  const { label, unit } = r.columns[key];
  const { owners, id, game, formula, source } = definition(r, key);
  const native = game?.measures?.includes(id)
    ? catalog[id as ColumnId]
    : undefined;
  const clock = id === "slots" && unit === "positions" && game?.window;
  const credit = source && formula && boxCredits(source, id);
  const period = game?.period;
  const basis = periodDenominator(period);
  const stat =
    native &&
    unit === (period ? native.unit.replace("/G", "/" + basis) : native.unit)
      ? native
      : undefined;
  const population =
    source?.kind === "summary" && source.name === r.view && cohort(r.request);
  const aggregate = population && cohortMetric(population, id);
  const summary = aggregate && aggregate.unit === unit ? aggregate : undefined;
  const distinct =
    !formula &&
    source?.kind === "summary" &&
    unit === "players" &&
    source.metrics.some(
      (m) =>
        m.id === id &&
        m.op === "distinct" &&
        m.column === "player" &&
        !m.weight,
    );
  const series =
    source?.kind === "summary" && source.name === r.view
      ? clubSeries(r)
      : undefined;
  const grouped =
    (series && (id === series.games ? "GP" : series.columns.get(id)?.label)) ??
    (source?.kind === "summary" && !summary
      ? summaryTerms(r, source.name, owners)?.caption(id)
      : undefined) ??
    (source?.kind === "summary" &&
    !summary &&
    !distinct &&
    label === id &&
    (!formula ||
      !unit.includes("/") ||
      unit.split("/").some((x) => x === "tests" || x === "rows"))
      ? shapes(r.request.stages).get(source.name)?.labels[id]
      : undefined);
  const caption = () => {
    if (grouped) return grouped;
    const expression = source && ratingExpression(source, id);
    if (expression) return expression;
    if (formula?.op === "count_if" && unit === "tests" && formula.tests?.length)
      return "Targets met";
    if (summary) return summary.label;
    if (distinct) return "Players";
    if (
      !formula &&
      id === "percentile" &&
      unit === "fraction" &&
      source?.rank?.percentile
    )
      return "Percentile";
    if (
      game &&
      id === "intervals" &&
      unit === "intervals" &&
      game.measures?.includes("avg_gap")
    )
      return "Games with a predecessor";
    if (game && !native && game.measures?.includes(id)) {
      const columns = owners.length
        ? {
            [id]: r.columns[key],
            intervals: r.columns[[...owners, "intervals"].join(".")],
          }
        : r.columns;
      const measurement = studyGameField(game, id, columns);
      if (measurement) {
        if (measurement.metric === "gap")
          return "Average days since previous selected game";
        const title = scopedMeasure(game, id);
        if (title) return title;
      }
    }
    if (
      period &&
      unit === "periods" &&
      game.measures.includes(id) &&
      periodResult(id)
    )
      return outcomeLabel(id, period)!;
    if (clock) return clocks[clock.clock ?? "appearance"];
    if (game && id === "games" && sampleField(r, key))
      return period ? "Participating games" : "Games";
    if (game && unit === "date" && (id === "first_date" || id === "last_date"))
      return id === "first_date" ? "First Date" : "Last Date";
    if (stat) {
      if (!period) return stat.label;
      if (["wins", "losses", "win_pct"].includes(id))
        return "Final game " + stat.label.toLowerCase();
      return stat.label.replace(
        /per game$/,
        "per " + (basis === "Q" ? "quarter" : basis),
      );
    }
    if (credit?.unit === unit) return unit;
    const ratio =
      source &&
      formula &&
      !owners.length &&
      creditRatio(source, key, r.columns);
    if (ratio) return ratio.label;
    const term =
      source &&
      formula &&
      !owners.length &&
      calculatedField(source, key, r.columns);
    if (term) return term.caption;
    if (
      formula &&
      ["per_minute", "ratio", "product"].includes(formula.op) &&
      (/\/(?:\d+ )?min$/.test(unit) ||
        (formula.op === "ratio" && unit.includes("/")))
    )
      return unit;
    return label === id ? readable(id) : label.replace(/per Q$/, "per quarter");
  };
  return {
    stat,
    clock,
    unit,
    distinct,
    summary,
    grouped,
    caption: caption(),
    owners,
  };
}

export function columnLabel(
  result: StudyResult,
  key: string,
  field = studyField(result, key),
) {
  const a = attendanceFor(result);
  if (a) {
    if (key === a.missed) return "Missed";
    if (key === a.played) return "Played";
    if (key === a.rate) return "Missed %";
    if (key === a.eligible) return "Eligible";
  }
  const { owners, caption } = field;
  return [...owners, caption].join(" · ");
}
export function format(
  v: number | string | null,
  unit: string,
  precision: number,
) {
  if (v === null) return "—";
  if (typeof v === "string") return v;
  if (unit === "fraction" || unitBasis(unit) === "average")
    return basketballNumber(v, unit === "fraction");
  if (unit === "percentage points") {
    const g = gapMagnitude("points", v);
    return (v < 0 ? "−" : "") + (g.small ? "<" : "") + g.value + " pp";
  }
  return inspectionValue(v, unit, precision);
}

// Coupled outcomes and distinct bounds need the source column's precision.
export function inspectionValue(
  v: number | string | null,
  unit: string,
  precision: number,
) {
  if (v === null) return "—";
  if (typeof v === "string") return unit === "date" ? shortDate(v) : v;
  if (unit === "fraction" || unit === "relative change")
    return (v * 100).toFixed(2) + "%";
  if (unit === "percentage points") return v.toFixed(2) + " pp";
  return v.toLocaleString("en-US", { maximumFractionDigits: precision });
}

/** Rounding cannot turn a non-zero uncertainty interval into an exact value. */
function boundLabels(
  range: (string | number)[],
  unit: string,
  precision: number,
) {
  let values = range.map((v) => inspectionValue(v, unit, precision));
  if (new Set(range).size !== new Set(values).size) {
    const isRate = unit === "fraction" || unit === "relative change";
    // Use the first precision that actually separates the bounds. Going
    // straight to the floating-point representation breaks phone tables.
    for (let digits = (isRate ? 2 : precision) + 1; digits <= 12; digits++) {
      const label = new Intl.NumberFormat("en-US", {
        style: isRate ? "percent" : "decimal",
        maximumFractionDigits: digits,
      });
      const more = range.map((v) =>
        typeof v === "string" ? v : label.format(v),
      );
      if (new Set(more).size === new Set(range).size) return more;
    }
    values = range.map((v) =>
      typeof v !== "number"
        ? v
        : isRate
          ? v.toLocaleString("en-US", {
              style: "percent",
              maximumSignificantDigits: 21,
              useGrouping: false,
            })
          : String(v),
    );
  }
  return values;
}

export function bounds(
  range: [string | number, string | number],
  unit: string,
  precision: number,
) {
  if (
    unit === "date" &&
    typeof range[0] === "string" &&
    typeof range[1] === "string" &&
    range.every((v) => /^\d{4}-\d{2}-\d{2}$/.test(String(v)))
  )
    return dateSpan(range[0], range[1]);
  return boundLabels(range, unit, precision).join("–");
}

// Keep ordinary display precision when it separates the possibilities.
// A smaller interval must stay distinguishable, even on a compact card.
export function outcomeLabels(range: number[], key: string, rate: boolean) {
  if (!rate && !key.startsWith("avg_")) return boundLabels(range, "number", 2);
  const labels = range.map((v) => basketballNumber(v, rate));
  if (new Set(range).size === new Set(labels).size) return labels;
  return boundLabels(range, rate ? "fraction" : "number", 2);
}
export function outcomeRange(
  range: [number, number],
  key: string,
  rate: boolean,
  metric = key.replace(/^(avg|total|median|max|min)_/, ""),
) {
  const labels = outcomeLabels(range, key, rate);
  // A dash between two signs reads as another minus.
  return signedMetrics.has(metric)
    ? labels.map((v, i) => signedText(range[i], v)).join(" to ")
    : labels.join("–");
}

// The engine supplies counts or weighted shooting totals. Format each
// input for display only, without dividing the labels to obtain the rate.
export function rateLabels(row: StudyRow, key: string) {
  const ranges = row.evidence.rate_ranges?.[key];
  return row.rate_inputs[key]?.map((value, i) => {
    const range = ranges?.[i];
    if (range) return bounds(range, "number", 3);
    return value == null ? null : amount(value);
  });
}

/** Use only the engine's coupled bounds. The displayed counts alone cannot
 * establish which combinations of participation and team are possible. */
export function attendanceRange(result: StudyResult) {
  const a = attendanceFor(result);
  const row = result.rows[0];
  if (
    !a ||
    result.complete ||
    !row?.evidence.uncertain_measures.includes(a.rate)
  )
    return;
  const interval = row.evidence.value_ranges[a.rate];
  if (!interval || looseRateBound(interval) || interval[0] === interval[1])
    return;
  return bounds(interval, "fraction", 2);
}

/** Only engine-enumerated histories distinguish discrete alternatives
 * from a bound. Keep their original order for the associated dates. */
export function possibilities(r: StudyResult, row: StudyRow, key: string) {
  const { unit, precision } = r.columns[key];
  const outcomes = row.evidence.outcomes;
  if (outcomes?.length && outcomes.every((o) => o[key] != null)) {
    const options = [...new Set(outcomes.map((o) => o[key]))];
    if (options.length > 1) {
      const values = options.map((v) => inspectionValue(v, unit, precision));
      if (new Set(values).size === values.length)
        return (
          "Possible " +
          new Intl.ListFormat("en", { type: "disjunction" }).format(values)
        );
    }
  }
  const interval = row.evidence.value_ranges[key];
  const a = attendanceFor(r);
  if (a && key === a.rate && looseRateBound(interval))
    return "Unresolved roster dates";
  if (a && interval && !row.missing.includes(key)) {
    const [lo, hi] = interval;
    if (
      (key === a.eligible || key === a.missed || key === a.played) &&
      typeof lo === "number" &&
      lo !== hi
    )
      return "At least " + format(lo, unit, precision);
  }
  if (interval)
    return (
      (row.missing.includes(key) ? "Within " : "Possible ") +
      bounds(interval, unit, precision)
    );
}

export function histories(r: StudyResult, row: StudyRow) {
  return (row.evidence.outcomes ?? []).map((outcome) =>
    Object.entries(outcome)
      .map(([k, v]) => {
        const c = r.columns[k];
        if (!c) return readable(k) + " " + (v ?? "—");
        return (
          columnLabel(r, k) + " " + inspectionValue(v, c.unit, c.precision)
        );
      })
      .join(" · "),
  );
}

export function studyDates({
  values: { first_date: start, last_date: end },
}: StudyRow) {
  return validDate(start) && validDate(end) ? dateSpan(start, end) : "";
}
