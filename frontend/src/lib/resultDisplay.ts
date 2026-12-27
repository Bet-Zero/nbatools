import {
  metricLabels,
  type GameResult,
  type BoxStats,
  type Metric,
  type ResultRow,
} from "../api/search";
import { advanced, independent, percentages, ratings } from "./search";

export function displayUnit(result: GameResult) {
  if (result.rows?.length === 1) {
    const event = individualEvent(result, result.rows[0]);
    if (event?.rate) return event.title;
  }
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
  return result.unit.replace("FG3M", "3PM").replace("FG3A", "3PA");
}

const standard = new Intl.NumberFormat("en-US");
const small = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 4 });

function displayNumber(value: number, fixed = false) {
  // A verified tenth of a second is 1/600 minute. Keep positive playing
  // time and other small nonzero values distinct from a measured zero.
  if (value !== 0 && Math.abs(value) < 0.01) return small.format(value);
  return fixed ? value.toFixed(2) : standard.format(value);
}

export function amount(value?: number | null) {
  return value == null ? "—" : displayNumber(value);
}
export function plural(value: number, singular: string) {
  return amount(value) + " " + singular + (value === 1 ? "" : "s");
}

// Only round at the display boundary. Keep the source number for ranks,
// differences, inspection and downloads. Never turn a small rate into zero.
const tenth = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const percent = new Intl.NumberFormat("en-US", {
  style: "percent",
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const smallPercent = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumSignificantDigits: 4,
});
export function basketballNumber(value: number, fraction = false) {
  // Percent formatting scales the original decimal. Multiplying a binary
  // float by 100 first can move an exact half-tenth below the boundary.
  const tiny = value !== 0 && Math.abs(value) < (fraction ? 0.0005 : 0.05);
  return (
    fraction ? (tiny ? smallPercent : percent) : tiny ? small : tenth
  ).format(value);
}

export function percentage(metric: Metric, value?: number | null) {
  if (value == null) return "—";
  if (
    [
      "fg_pct",
      "fg3_pct",
      "ft_pct",
      "efg_pct",
      "ts_pct",
      "fta_rate",
      "win_pct",
    ].includes(metric)
  )
    return basketballNumber(value, true);
  return displayNumber(value * (advanced.has(metric) ? 1 : 100), true) + "%";
}

export function gameStat(
  key: string,
  value?: string | number | null,
  stats?: BoxStats,
) {
  if (value == null && stats) {
    const low = stats[key + "_min"];
    const high = stats[key + "_max"];
    if (typeof low === "number" && typeof high === "number")
      return low === high ? amount(low) : amount(low) + "–" + amount(high);
  }
  if (typeof value === "string") return value;
  const metric = key.replace(/^(opp|team)_/, "") as Metric;
  if (value != null && ratings.has(metric)) return displayNumber(value, true);
  return percentages.has(metric) ? percentage(metric, value) : amount(value);
}

// For a single player a double- or triple-double is a yes/no observation
// per appearance. Its average is the fraction of games with that event.
export function individualEvent(result: GameResult, row: ResultRow) {
  const q = result.request;
  if (q.metric !== "double_double" && q.metric !== "triple_double") return;
  const n = row.sample.performances,
    count = row.sample.total;
  const value = Array.isArray(row.value) ? row.answer_value : row.value;
  const rate = q.calculation === "average";
  if (
    result.group_count !== 1 ||
    result.context_only ||
    n !== row.sample.games ||
    (!rate && q.calculation !== "total") ||
    q.analysis ||
    q.rank ||
    q.sequence ||
    q.period ||
    q.split_by_player ||
    q.matchup ||
    q.group_by !== "player" ||
    q.player_ids?.length !== 1 ||
    row.player_id !== q.player_ids[0] ||
    (q.basis && q.basis !== "game") ||
    result.complete === false ||
    result.membership_complete === false ||
    result.display_complete === false ||
    row.evidence?.sample_complete === false ||
    row.evidence?.membership_complete === false ||
    row.evidence?.uncertain_measures.length ||
    !Number.isInteger(n) ||
    n < 1 ||
    count == null ||
    !Number.isInteger(count) ||
    count < 0 ||
    count > n ||
    value !== (rate ? count / n : count)
  )
    return;
  const name = q.metric === "double_double" ? "double-double" : "triple-double";
  return {
    rate,
    count,
    name,
    title: name.charAt(0).toUpperCase() + name.slice(1) + " rate",
  };
}

export function valueText(result: GameResult, row: ResultRow) {
  const { calculation, metric } = result.request;
  if (calculation === "games") return amount(row.sample.performances);
  if (result.request.matchup?.kind === "frequency")
    return row.sample.average == null
      ? "Undefined"
      : percentage("win_pct", row.sample.average);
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
  if (value == null && result.period_measure) {
    if (row.evidence?.uncertain_measures.includes(result.period_measure))
      return "No exact value";
    return row.evidence?.missing?.includes(result.period_measure)
      ? "Missing"
      : "Undefined";
  }
  if (value == null && calculation === "rate")
    return row.sample.denominator === 0 ? "Undefined" : "Missing";
  if (value == null) return "—";
  if (
    result.request.basis === "on_off" &&
    metric === "plus_minus" &&
    calculation === "total"
  )
    return (value > 0 ? "+" : "") + amount(value);
  // Game-based offensive and defensive ratings include their possessions.
  // Without that pair we only have the NBA's one-decimal season rating.
  // Net rating has no single denominator, even with game-level data.
  if (
    calculation === "rate" &&
    (metric === "def_rating" || metric === "off_rating") &&
    row.sample.denominator == null &&
    row.sample.numerator == null &&
    Number.isInteger(value * 10)
  )
    return value.toFixed(1);
  if (individualEvent(result, row)?.rate) return basketballNumber(value, true);
  if (percentages.has(metric) && !independent.has(calculation))
    return percentage(metric, value);
  if (calculation === "average" && !ratings.has(metric))
    return basketballNumber(value);
  return displayNumber(
    value,
    calculation === "rate" ||
      (ratings.has(metric) && !independent.has(calculation)),
  );
}

// Legacy rankings retain the order of the verified games in row.rank.
// The evidence is authoritative even when a different row is uncertain.
export function placement(result: GameResult, row: ResultRow) {
  const e = row.evidence;
  return {
    position: e ? e.verified_rank : row.rank,
    tied: e?.verified_tied ?? row.tied ?? 1,
    certain: e?.position_complete ?? result.complete !== false,
    tiesCertain: e?.ties_complete ?? result.complete !== false,
  };
}

// Only refine labels whose original numbers differ. Ranking and signed
// differences always use the supplied source values.
export function distinctLabels(
  numbers: (number | null | undefined)[],
  fraction = false,
) {
  const groups = new Map<string, Set<number>>();
  for (const value of numbers) {
    if (value == null || !Number.isFinite(value)) continue;
    const label = basketballNumber(value, fraction);
    const group = groups.get(label) ?? new Set<number>();
    group.add(value);
    groups.set(label, group);
  }
  const overrides = new Map<number, string>();
  for (const [label, values] of groups) {
    if (values.size < 2) continue;
    for (let digits = 2; digits <= 3; digits++) {
      const format = new Intl.NumberFormat("en-US", {
        style: fraction ? "percent" : "decimal",
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });
      const labels = [...values].map(format.format);
      if (new Set(labels).size !== values.size) continue;
      [...values].forEach((v, i) => {
        if (labels[i] !== label) overrides.set(v, labels[i]);
      });
      break;
    }
  }
  return overrides;
}
