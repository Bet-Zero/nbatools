import type { Identity, StudyResult, StudyRow } from "../api/study";
import { attendanceFor, looseRateBound } from "./missedGames";
import { amount, basketballNumber } from "./resultDisplay";
import { clocks, readable } from "./studies";
export function name(row: Identity) {
  return (
    Object.entries(row.labels)
      .map(([key, value]) => {
        if (key === "period_result") return "Period " + value;
        if (key === "outcome" && "period_result" in row.labels)
          return "Final " + value;
        if (key === "passer") return "Passer " + value;
        return value;
      })
      .join(" · ") || "All groups"
  );
}
export function columnLabel(result: StudyResult, key: string) {
  const a = attendanceFor(result);
  if (a) {
    if (key === a.missed) return "Missed";
    if (key === a.played) return "Played";
    if (key === a.rate) return "Missed %";
    if (key === a.eligible) return "Eligible";
  }
  if (key === "slots") {
    const s = result.request.stages.find((x) => x.name === result.view);
    if (s?.kind === "games" && s.window)
      return clocks[s.window.clock ?? "appearance"];
  }
  const names = key.split(".");
  const id = names.pop()!;
  const { label, unit } = result.columns[key];
  // Auto-named arithmetic steps can have the same label at several scales.
  // The unit supplied by the result specifies the actual numerator and basis.
  const calculated =
    label === id &&
    (/\/(?:\d+ )?min$/.test(unit) || (id === "ratio" && unit.includes("/")));
  return [
    ...names,
    calculated
      ? unit
      : label === id
        ? readable(id)
        : label.replace(/per Q$/, "per quarter"),
  ].join(" · ");
}
export function format(
  v: number | string | null,
  unit: string,
  precision: number,
) {
  if (v === null) return "—";
  if (typeof v === "string") return v;
  if (unit === "fraction" || unit.endsWith("/G"))
    return basketballNumber(v, unit === "fraction");
  return inspectionValue(v, unit, precision);
}

// Coupled outcomes and distinct bounds need the source column's precision.
export function inspectionValue(
  v: number | string | null,
  unit: string,
  precision: number,
) {
  if (v === null) return "—";
  if (typeof v === "string") return v;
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
) {
  return outcomeLabels(range, key, rate).join("–");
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
