import type { PeriodScope } from "./study";
import columns from "./statLines.json";

// This is the shipped engine catalog, never the columns sent by a caller.
// An expression in a linked study cannot register a scalar or filter.
type MetricOf<K> = K extends `avg_${infer M}` | `total_${infer M}`
  ? M
  : K extends "games" | "wins" | "losses"
    ? never
    : K;
type Scalar = MetricOf<keyof typeof columns>;

const names: Record<string, string> = {};
export const credits: Record<string, string> = {};
export const totalUnits: Record<string, string> = {};
export const averageUnits: Record<string, string> = {};
export const fractionMetrics = new Set<Scalar>();

/** Only engine catalog entries, never a client-provided column with a similar name. */
export function catalogFraction(metric: string) {
  if (!fractionMetrics.has(metric as Scalar)) return;
  const c = columns[metric as keyof typeof columns];
  return {
    denominator: c.denominator,
    maximum: "maximum_fraction" in c ? c.maximum_fraction : undefined,
  };
}

for (const [key, spec] of Object.entries(columns)) {
  const { metric, calculation, unit, label } = spec;
  if (calculation === "rate" && key === metric && unit === "fraction") {
    fractionMetrics.add(metric as Scalar);
    names[metric] = label;
    if (metric !== "win_pct") averageUnits[metric] = label;
  } else if (
    (calculation === "average" && key === "avg_" + metric) ||
    (calculation === "total" && key === "total_" + metric)
  ) {
    const title = label
      .replace(/^Total /, "")
      .replace(/ per game$| · total$/, "");
    names[metric] ??= title;
    if (calculation === "total") totalUnits[metric] = unit;
    else averageUnits[metric] = unit;
    // A credit can be counted. A signed margin needs its own grammar.
    if (
      metric !== "plus_minus" &&
      spec.inputs.length === 1 &&
      spec.inputs[0] === metric
    )
      credits[metric] ??= title.toLowerCase();
  }
}

// A fixed period keeps its name on the card. An engine average uses
// the span instead. All extra periods in one final count as one sample.
export function periodDenominator(period?: PeriodScope | null) {
  if (!period) return "G";
  if (period === "OT") return "OT game";
  return period.startsWith("Q") || period === "quarters" ? "Q" : "half";
}
export function periodCaption(period: string) {
  return period === "OT" || period === "quarters" || period === "halves"
    ? periodDenominator(period)
    : period;
}
export function boxUnit(unit: string) {
  return unit.replaceAll("FG3M", "3PM").replaceAll("FG3A", "3PA");
}

export function creditNoun(label: string, value: number) {
  if (value !== 1 || label.endsWith("series")) return label;
  if (label.endsWith("ies")) return label.slice(0, -3) + "y";
  return label.replace(/(ss|ch|sh|x)es$|s$/, "$1");
}

export const scalarLabels = names as Record<Scalar, string>;

export const perGameLabels: Record<string, string> = {
  ...averageUnits,
  pts: "PPG",
  reb: "RPG",
  ast: "APG",
  stl: "SPG",
  blk: "BPG",
  minutes: "MPG",
  fg3m: "3PM/G",
  fg3a: "3PA/G",
  fta_rate: "FTA/FGA",
};
