import {
  metricLabels,
  type GameResult,
  type Metric,
  type ResultRow,
} from "../api/search";
import { advanced, independent, rates, ratings } from "./search";

export function displayUnit(result: GameResult) {
  if (
    result.request.metric === "usg_pct" &&
    !independent.has(result.request.calculation)
  )
    return metricLabels.usg_pct;
  if (result.request.period === "OT") {
    if (result.unit === "periods") return "overtime games";
    return result.unit.replace(" / OT", " / OT game");
  }
  if (result.unit === "series_count") return "series";
  return result.unit;
}

const integer = new Intl.NumberFormat("en-US");
export function amount(value?: number | null) {
  return value == null ? "—" : integer.format(value);
}
export function plural(value: number, singular: string) {
  return amount(value) + " " + singular + (value === 1 ? "" : "s");
}

export function percentage(metric: Metric, value?: number | null) {
  if (value == null) return "—";
  return (value * (advanced.has(metric) ? 1 : 100)).toFixed(2) + "%";
}

export function gameStat(key: string, value?: string | number | null) {
  if (typeof value === "string") return value;
  const metric = key.replace(/^(opp|team)_/, "") as Metric;
  if (value != null && ratings.has(metric)) return value.toFixed(2);
  return rates.has(metric) ||
    metric === "standing_pct" ||
    metric === "pregame_pct"
    ? percentage(metric, value)
    : amount(value);
}

export function valueText(result: GameResult, row: ResultRow) {
  const { calculation, metric } = result.request;
  if (calculation === "games") return amount(row.sample.performances);
  if (calculation === "record")
    return amount(row.sample.wins) + "–" + amount(row.sample.losses);
  const value =
    row.answer_value !== undefined
      ? row.answer_value
      : Array.isArray(row.value)
        ? calculation === "average" || calculation === "rate"
          ? row.sample.average
          : calculation === "count"
            ? row.sample.performances
            : row.sample.total
        : row.value;
  if (value == null) return "—";
  if (
    result.request.basis === "on_off" &&
    metric === "plus_minus" &&
    calculation === "total"
  )
    return (value > 0 ? "+" : "") + amount(value);
  if (rates.has(metric) && !independent.has(calculation))
    return percentage(metric, value);
  return calculation === "average" ||
    calculation === "rate" ||
    (ratings.has(metric) && !independent.has(calculation))
    ? value.toFixed(2)
    : amount(value);
}
