import type { Stage, StudyRow } from "../api/study";
import { scoreFieldLabel } from "./scoreField";
import {
  metricLabels,
  type GameResult,
  type BoxStats,
  type Metric,
  type ResultRow,
  type RowEvidence,
} from "../api/search";
import {
  perSubject,
  groups,
  matchupStat,
  advanced,
  independent,
  isFraction,
  winContext,
  percentages,
  ratings,
} from "./search";

// A descriptive row caption is not an identity. Use a typed, matching
// subject for subject-only groups and for individual performances. Other
// dimensions (presence, stints, opposing clubs, etc.) must stay attached.
export function groupSubject(row: ResultRow) {
  const g = row.group;
  if (!g || Object.keys(g).some((k) => !["player", "team", "game"].includes(k)))
    return;
  if (g.player != null && g.team == null && g.player === row.player_id)
    return row.player_name || undefined;
  if (g.team != null && g.player == null && g.team === row.team_id)
    return row.team_abbrs?.length === 1
      ? row.team_abbrs[0]
      : row.team_name || undefined;
}

// In the scalar contract, grouping player boxes without player as a
// key pools appearances. The same fixture can count more than once.
// A regrouped team game in a study is a different denominator.
export function appearanceGroups(q: GameResult["request"]) {
  const by: readonly string[] = groups(q);
  return (
    q.subject !== "team" &&
    !q.player_ids?.length &&
    !q.period &&
    !q.sequence &&
    !q.matchup &&
    !q.split_by_player &&
    !q.court_minutes &&
    !q.analysis &&
    (!q.basis || q.basis === "game") &&
    by.length > 0 &&
    !by.includes("player") &&
    !by.includes("game")
  );
}
export function appearanceUnit(q: GameResult["request"]) {
  if (!appearanceGroups(q)) return;
  if (q.calculation === "count") return "Appearances";
  if (q.calculation === "average" && !percentages.has(q.metric))
    return matchupStat(q.metric) + " per appearance";
}

export function displayUnit(result: GameResult) {
  const pooled = appearanceUnit(result.request);
  if (pooled) return pooled;
  const event = eventUnit(result.request);
  if (event) return event;
  if (
    result.request.metric === "usg_pct" &&
    !independent.has(result.request.calculation)
  )
    return metricLabels.usg_pct;
  const q = result.request;
  if (
    (!q.basis || q.basis === "game") &&
    !q.matchup &&
    !q.sequence &&
    !q.analysis &&
    (q.calculation === "average" || q.calculation === "total")
  ) {
    const score = scoreFieldLabel(q.metric, q.calculation, q.period);
    if (score) return score;
  }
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
  return fixed ? value.toFixed(2) : standard.format(value === 0 ? 0 : value);
}

/** NBA rotation times use tenths of a second. Round once before splitting units. */
export function elapsedMinutes(time: number) {
  const ticks = Math.round(time * 600);
  return (
    Math.floor(ticks / 600) + " min " + ((ticks % 600) / 10).toFixed(1) + " s"
  );
}

const shotUnits: Record<string, [string, string]> = {
  fg_pct: ["FGM", "FGA"],
  fg3_pct: ["3PM", "3PA"],
  ft_pct: ["FTM", "FTA"],
  fta_rate: ["FTA", "FGA"],
};

// Only raw shooting counts use these units. Weighted rates have their own basis.
export function shotCounts(
  metric: string,
  numerator: string,
  denominator: string,
) {
  const [made, attempted] = shotUnits[metric];
  return numerator + " " + made + " / " + denominator + " " + attempted;
}

export function amount(value?: number | null) {
  return value == null ? "—" : displayNumber(value);
}
// The engine can bound the requested rate without bounding its inputs
// (and vice versa). Never treat an unbounded subtotal as a final volume.
export function sampleInputs(
  row: ResultRow,
  key: string,
  pair: readonly (number | null | undefined)[],
  separator = "/",
) {
  const ranges = row.evidence?.rate_ranges?.[key];
  const partial =
    row.evidence?.sample_complete === false &&
    !ranges?.some(Boolean) &&
    pair.some((n) => n != null);
  const parts = pair.map(
    (n, i) => ranges?.[i]?.map(amount).join("–") ?? amount(n),
  );
  const text =
    Object.hasOwn(shotUnits, key) && parts.length === 2
      ? shotCounts(key, parts[0], parts[1])
      : parts.join(separator);
  return text + (partial ? " verified" : "");
}
const ordinal = new Intl.PluralRules("en", { type: "ordinal" });
export function ordinalLabel(n: number) {
  const category = ordinal.select(n);
  return (
    n +
    (category === "one"
      ? "st"
      : category === "two"
        ? "nd"
        : category === "few"
          ? "rd"
          : "th")
  );
}

export function plural(value: number, singular: string) {
  if (singular === "series") return amount(value) + " series";
  if (value !== 1 && singular === "stretch")
    return amount(value) + " stretches";
  if (value !== 1 && singular === "loss") return amount(value) + " losses";
  if (value !== 1 && singular === "half") return amount(value) + " halves";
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
  ).format(value === 0 ? 0 : value);
}

export function percentage(metric: Metric, value?: number | null) {
  if (value == null) return "—";
  if (isFraction(metric) && !winContext.has(metric))
    return basketballNumber(value, true);
  return advanced.has(metric)
    ? basketballNumber(value) + "%"
    : displayNumber(value * 100, true) + "%";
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

export function doubleName(metric: string) {
  return metric === "double_double"
    ? "double-double"
    : metric === "triple_double"
      ? "triple-double"
      : undefined;
}

// A yes/no credit averaged per player is a frequency. A result for
// totals, seasons, games or a team must keep its own denominator.
export function eventUnit(q: GameResult["request"]) {
  const name = doubleName(q.metric);
  if (
    name &&
    q.calculation === "average" &&
    q.subject !== "team" &&
    !q.analysis &&
    !q.rank &&
    !q.period &&
    !q.sequence &&
    !q.matchup &&
    (!q.basis || q.basis === "game") &&
    !q.split_by_player &&
    perSubject(q) &&
    q.player_ids?.length
  )
    return name.charAt(0).toUpperCase() + name.slice(1) + " rate";
}

// For a single player a double- or triple-double is a yes/no observation
// per appearance. Its average is the fraction of games with that event.
export function individualEvent(result: GameResult, row: ResultRow) {
  const q = result.request;
  const name = doubleName(q.metric);
  if (!name) return;
  const n = row.sample.performances,
    count = row.sample.total;
  const list =
    q.calculation === "games" &&
    Array.isArray(row.value) &&
    row.log_metric === q.metric;
  const value = list
    ? row.sample.average
    : Array.isArray(row.value)
      ? row.answer_value
      : row.value;
  const rate = q.calculation === "average" || list;
  if (
    result.context_only ||
    n !== row.sample.games ||
    (!rate && q.calculation !== "total") ||
    q.analysis ||
    q.rank ||
    q.sequence ||
    q.period ||
    q.split_by_player ||
    q.matchup ||
    q.subject === "team" ||
    !perSubject(q) ||
    row.player_id == null ||
    !q.player_ids?.includes(row.player_id) ||
    (row.group?.player != null && row.group.player !== row.player_id) ||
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
  return {
    rate,
    count,
    name,
    title: name.charAt(0).toUpperCase() + name.slice(1) + " rate",
  };
}

// The season feed publishes rounded ratings, but pace can retain
// hundredths. A measured game rate has its own possession pair.
export function ratingText(metric: string, value: number, pooled = false) {
  const text = value.toFixed(
    pooled || metric === "pace" || !Number.isInteger(value * 10) ? 2 : 1,
  );
  return signedMetrics.has(metric)
    ? signedText(value, text)
    : text.replace(/^-/, "−");
}
// These credits have a direction. A plain positive number reads as a
// quantity, so every display uses the sign, once, with a real minus.
export const signedMetrics = new Set(["net_rating", "plus_minus"]);
export function signedText(value: number, text: string) {
  return (
    (value > 0 && !text.startsWith("+") ? "+" : "") + text.replace(/^-/, "−")
  );
}
export function creditText(metric: string, value: number | null, text: string) {
  return value != null && signedMetrics.has(metric)
    ? signedText(value, text)
    : text;
}
// A perfect (or winless) record can have a known rate while its final
// number of decisions remains open. This is the same pair in the board,
// the evidence grid and the downloaded standalone files.
export function recordFigures(row: ResultRow) {
  const { wins, losses } = row.sample;
  const e = row.evidence;
  const verified =
    !!e &&
    (!e.sample_complete ||
      e.uncertain_measures.some(
        (k) => k === "wins" || k === "losses" || k === "win_pct",
      ));
  const line =
    amount(wins) + "–" + amount(losses) + (verified ? " verified" : "");
  const v = row.answer_value !== undefined ? row.answer_value : row.value;
  const exact =
    typeof v === "number" &&
    (Array.isArray(row.value) || row.value === v) &&
    wins != null &&
    losses != null &&
    Number.isSafeInteger(wins) &&
    Number.isSafeInteger(losses) &&
    wins >= 0 &&
    losses >= 0 &&
    v === wins / (wins + losses) &&
    (!e ||
      (e.eligibility_complete &&
        e.membership_complete &&
        !e.value_ranges?.win_pct &&
        !e.uncertain_measures.includes("win_pct") &&
        !e.missing?.includes("win_pct")));
  const range = e?.value_ranges?.win_pct;
  let percent = exact ? percentage("win_pct", v) : "Unsettled";
  if (
    !exact &&
    range &&
    range.length === 2 &&
    range.every(Number.isFinite) &&
    range[0] >= 0 &&
    range[0] < range[1] &&
    range[1] <= 1 &&
    e.uncertain_measures.includes("win_pct") &&
    typeof v === "number" &&
    range[0] <= v &&
    range[1] >= v
  ) {
    const labels = distinctLabels(range, true);
    percent =
      "Possible " +
      range.map((n) => labels?.get(n) ?? basketballNumber(n, true)).join("–");
  }
  return { line, verified, exact, percent };
}

export function valueText(result: GameResult, row: ResultRow) {
  const { calculation, metric } = result.request;
  if (calculation === "games") return amount(row.sample.performances);
  if (result.request.matchup?.kind === "frequency")
    return row.sample.average == null
      ? "Undefined"
      : percentage("win_pct", row.sample.average);
  if (calculation === "record") {
    const f = recordFigures(row);
    return f.verified && f.exact ? f.percent + " · " + f.line : f.line;
  }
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
    metric === "plus_minus" &&
    ["average", "total", "high", "low"].includes(calculation)
  )
    return creditText(
      metric,
      value,
      calculation === "average" ? basketballNumber(value) : amount(value),
    );
  if (
    (calculation === "rate" || calculation === "average") &&
    ratings.has(metric)
  )
    return ratingText(
      metric,
      value,
      row.sample.denominator != null || row.sample.numerator != null,
    );
  if (eventUnit(result.request))
    return individualEvent(result, row)?.rate
      ? basketballNumber(value, true)
      : "Unavailable";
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

// A missing clock can leave even the attainable set of ranks unresolved.
// The engine reserves room for all affected groups conservatively.
export function clockBounds(s?: Stage) {
  return (
    s?.kind === "games" &&
    !!s.rank &&
    !s.rank.focus_id &&
    !!s.compute?.some((x) => x.op === "per_minute")
  );
}

// Legacy rankings retain the order of the verified games in row.rank.
// The evidence is authoritative even when a different row is uncertain.
// Eligibility, presence on a cutoff list, rank and a tie are distinct.
// A known qualification can coexist with a possible fall below the cut.
export function membershipLabel(
  e:
    | Pick<
        RowEvidence,
        "eligibility_complete" | "membership_complete" | "position_complete"
      >
    | undefined,
  top?: number | null,
  order?: string | null,
  bounds = false,
) {
  if (!e) return "";
  if (e.eligibility_complete === false) return "May not qualify";
  if (e.membership_complete !== false) return "";
  if (top && e.position_complete === false) {
    if (top === 1) return "First place uncertain";
    if (bounds || order === "asc")
      return (order === "asc" ? "Bottom " : "Top ") + top + " spot uncertain";
    return "May leave top " + top;
  }
  return "Membership uncertain";
}
export function gameMembership(result: GameResult, row: ResultRow) {
  const q = result.request;
  return membershipLabel(
    row.evidence,
    q.analysis?.top ?? (q.rank ? q.limit : undefined),
    q.rank,
  );
}

export function placement(result: GameResult, row: ResultRow) {
  const e = row.evidence;
  return {
    position: e ? e.verified_rank : row.rank,
    tied: e?.verified_tied ?? row.tied ?? 1,
    certain: e?.position_complete ?? result.complete !== false,
    tiesCertain: e?.ties_complete ?? result.complete !== false,
  };
}

// Preserve the precision of close scores among the first ten verified
// ranks. A score can be exact even when the final position is unresolved.
// This affects the number of digits only. It never certifies a place.
export function leadingPeer(row: StudyRow | ResultRow, key: string) {
  const e = row.evidence;
  const place = e?.verified_rank ?? row.rank;
  return (
    place != null &&
    Number.isSafeInteger(place) &&
    place > 0 &&
    place <= 10 &&
    !row.missing?.some((m) => m === key) &&
    !e?.uncertain_measures?.includes(key) &&
    !(e && "missing" in e && e.missing?.includes(key))
  );
}

// A rank within each club (or season) has separate peers. A close value
// in another group cannot change a player's apparent precision.
export function peerLabels<T>(
  rows: T[],
  read: (r: T) => number | null | undefined,
  fraction: boolean,
  within?: (r: T) => unknown[],
) {
  const groups = new Map<string, (number | null | undefined)[]>();
  const group = (x: T) => (within ? JSON.stringify(within(x)) : "");
  for (const x of rows) {
    const k = group(x),
      values = groups.get(k) ?? [];
    values.push(read(x));
    groups.set(k, values);
  }
  const labels = new Map<string, Map<number, string>>();
  for (const [k, v] of groups) {
    const overrides = distinctLabels(v, fraction);
    if (overrides.size) labels.set(k, overrides);
  }
  if (labels.size)
    return (x: T, value: number) => labels.get(group(x))?.get(value);
}

// Only refine labels whose original numbers differ. Ranking and signed
// differences always use the supplied source values.
export function distinctLabels(
  numbers: (number | null | undefined)[],
  fraction = false,
) {
  const groups = new Map<string, Set<number>>();
  // Two values less than half a tenth apart can land on opposite
  // sides of a rounding boundary. Treat them as one precision group,
  // without using the label or the rounded spread as a difference.
  const [left, right] = numbers;
  const adjacent =
    numbers.length === 2 &&
    left != null &&
    right != null &&
    Math.abs(left - right) * (fraction ? 100 : 1) < 0.05;
  for (const value of numbers) {
    if (value == null || !Number.isFinite(value)) continue;
    const label = basketballNumber(adjacent ? left : value, fraction);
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
