import type {
  ColumnId,
  GameRequest,
  GameResult,
  ResultRow,
} from "../../api/search";
import catalog from "../../api/statLines.json";
import {
  metricLabel,
  ratings,
  percentages,
  advanced,
  rateBasis,
  matchupStat,
} from "../../lib/search";
import { format } from "../../lib/studyDisplay";
import {
  basketballNumber,
  individualEvent,
  valueText,
} from "../../lib/resultDisplay";
import {
  display,
  labels,
  families,
  titleFor,
  splitTitle,
  isFraction,
} from "./split";

export function definition(metric: string, basis: string) {
  const key = metric as GameRequest["metric"];
  const units = rateBasis[key];
  if (units)
    return units + (basis === "game" ? " · Single game" : " · Combined totals");
  return (
    (metricLabel(key) || matchupStat(metric)) +
    (basis === "game"
      ? " · Single game"
      : basis === "total"
        ? " · Total"
        : " · Per game")
  );
}

export type Column = {
  key: string;
  title: string;
  description: string;
  metric: string;
  fraction?: boolean;
  percent?: boolean;
  get: (r: ResultRow) => number | null | undefined;
  show: (r: ResultRow) => string;
};

export function name(row: ResultRow) {
  return row.player_name || row.team_name || row.label || "All";
}

// Game lists and counts have no engine 'line'. Only additive totals from
// this exact sample may stand in for one. Never substitute visible games,
// reconstruct a ratio, or replace a missing field on a supplied line.
export function supportingAverage(r: ResultRow, metric: string) {
  if (r.line) return r.line[metric];
  const { totals, performances } = r.sample;
  const total = totals?.[metric];
  if (
    Object.hasOwn(labels, metric) &&
    !isFraction(metric) &&
    total != null &&
    performances > 0
  )
    return total / performances;
}

// Preserve tenths for ordinary figures. If two different samples would
// look tied, increase only that label's precision in the shared column.
// Never use the formatted string to decide a rank, tie or difference.
function comparable(column: Column, rows: ResultRow[]) {
  const fraction = !!column.fraction;
  const groups = new Map<string, Set<number>>();
  for (const row of rows) {
    const value = column.get(row);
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
  if (!overrides.size) return column;
  return {
    ...column,
    show: (row: ResultRow) => {
      const value = column.get(row);
      if (
        value != null &&
        overrides.has(value) &&
        column.show(row) === basketballNumber(value, fraction)
      )
        return overrides.get(value)!;
      return column.show(row);
    },
  };
}

export function requestedColumns(
  result: GameResult,
  samples: ResultRow[] = result.rows,
): Column[] {
  const cols = measures(result);
  const q = result.request;
  if (samples.length < 2 || q.calculation === "record" || result.drill != null)
    return cols;
  // A long field can contain hundreds of near-neighbours. Distinguish
  // the front of a ranking without expanding the entire table.
  const peers = q.rank
    ? samples.filter((row) => row.rank != null && row.rank <= 10)
    : samples;
  return cols.map((c, i) =>
    (q.rank && i > 0) ||
    !(
      c.fraction ||
      c.key.startsWith("avg_") ||
      (c.key === "primary" && q.calculation === "average")
    )
      ? c
      : comparable(c, peers),
  );
}

export function statColumn(k: ColumnId): Column {
  const spec = catalog[k];
  return {
    key: k,
    title:
      k === "games"
        ? "GP"
        : k.startsWith("avg_")
          ? labels[spec.metric] || spec.unit
          : spec.unit === "fraction"
            ? spec.label
            : k.startsWith("total_")
              ? "Total " + matchupStat(spec.metric)
              : spec.unit,
    description:
      spec.unit === "fraction" ? definition(spec.metric, "rate") : spec.label,
    metric: k === "games" ? "games" : spec.metric,
    fraction: spec.unit === "fraction",
    get: (r) => r.values?.[k],
    show: (r) => {
      const n = r.values?.[k];
      return n == null
        ? r.missing?.includes(k)
          ? "Missing"
          : "Undefined"
        : format(n, spec.unit, spec.precision);
    },
  };
}

function measures(result: GameResult): Column[] {
  const q = result.request;
  if (
    q.calculation === "games" &&
    result.group_count === 1 &&
    result.drill == null
  ) {
    // The API embeds at most five games. The verified totals and denominator
    // belong to the full selection, including any games still off the page.
    const overview = ["pts", "reb", "ast"].flatMap((metric): Column[] => {
      const get = (r: ResultRow) => supportingAverage(r, metric);
      return get(result.rows[0]) == null
        ? []
        : [
            {
              key: "avg_" + metric,
              metric,
              title: labels[metric],
              description: definition(metric, "average"),
              get,
              show: (r) => display(get(r), metric),
            },
          ];
    });
    if (overview.length) return overview;
  }
  if (q.analysis) {
    const plan = q.analysis;
    const keys = plan.measures.filter(
      (k) =>
        k !== "games" || plan.measures.length === 1 || plan.rank_by === "games",
    );
    if (plan.rank_by)
      keys.unshift(...keys.splice(keys.indexOf(plan.rank_by), 1));
    return keys.map(statColumn);
  }
  const event =
    result.rows.length === 1 && individualEvent(result, result.rows[0]);
  const rate =
    !!(event && event.rate) ||
    (["average", "rate"].includes(q.calculation) && percentages.has(q.metric));
  return [
    {
      key: "primary",
      metric: q.metric,
      title:
        event && event.rate
          ? event.title
          : q.calculation === "record"
            ? "W–L"
            : ratings.has(q.metric) &&
                ["rate", "average"].includes(q.calculation)
              ? metricLabel(q.metric)
              : q.calculation === "average"
                ? labels[q.metric] || result.unit
                : q.calculation === "total"
                  ? matchupStat(q.metric)
                  : result.unit,
      fraction: q.calculation === "record" || (rate && !advanced.has(q.metric)),
      percent: rate,
      description:
        event && event.rate
          ? "Share of games with a " + event.name
          : q.calculation === "record"
            ? "Wins and losses in the selected games"
            : definition(q.metric, q.calculation),
      get: (r) => (typeof r.value === "number" ? r.value : null),
      show: (r) => valueText(result, r),
    },
  ];
}

export function tableColumns(
  result: GameResult,
  selected: Column[],
  family: string,
  mine: string[],
) {
  if (family === "Compact" && result.request.calculation === "record") {
    return [
      ...selected,
      {
        key: "record_pct",
        metric: "win_pct",
        title: "Win %",
        description: "Wins divided by games played",
        fraction: true,
        get: (row: ResultRow) =>
          typeof row.value === "number" ? row.value : null,
        show: (row: ResultRow) => display(row.value, "win_pct"),
      },
    ];
  }
  const preset =
    family === "Mine"
      ? mine
      : family === "Compact"
        ? result.request.analysis
          ? []
          : families.Compact
        : families[family];
  const used = new Set(
    result.request.calculation === "record"
      ? []
      : selected.map((c) => c.metric),
  );
  const extra = preset
    .filter((k) => !used.has(k) && result.rows.some((r) => r.line?.[k] != null))
    .map(
      (k): Column => ({
        key: "line_" + k,
        metric: k,
        title: labels[k] || k.toUpperCase() + "/G",
        description: definition(k, "average"),
        fraction: isFraction(k),
        get: (r) => r.line?.[k],
        show: (r) => display(r.line?.[k], k),
      }),
    );
  return [...selected, ...extra];
}

export function splitColumns(
  result: GameResult,
  family: string,
  mine: string[],
  samples = result.rows,
) {
  const q = result.request;
  const requested = requestedColumns(result, samples).map(
    (c): Column => ({
      ...c,
      title: q.analysis
        ? titleFor(c.key as ColumnId)
        : q.calculation === "games"
          ? c.title
          : splitTitle(q) || c.title,
    }),
  );
  return {
    requested,
    columns: tableColumns(
      result,
      requested,
      q.calculation === "record" ? family : "Mine",
      family === "Mine" ? mine : families[family],
    ),
  };
}

export function signed(n: number, precision = 2) {
  if (!n) return "0";
  const value = Math.abs(n);
  const small = 10 ** -precision;
  return (
    (n < 0 ? "−" : "+") +
    (value < small ? "<" + small : value.toFixed(precision))
  );
}
const perGame = new Set(
  Object.values(labels).filter((t) => t.endsWith("/G") || t.endsWith("PG")),
);
const hundredths = new Intl.NumberFormat("en-US", {
  useGrouping: false,
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

// Share the same magnitude across comparisons and charts. A small
// nonzero difference must not disappear into a displayed tie.
export function gapMagnitude(
  title: string,
  signedAmount: number,
  whole = false,
) {
  const amount = Math.abs(signedAmount);
  const ordinary = perGame.has(title) && amount >= 0.1;
  const formatted =
    whole && Number.isInteger(amount)
      ? String(amount)
      : ordinary
        ? basketballNumber(amount)
        : hundredths.format(amount);
  const small = amount > 0 && formatted === "0.00";
  return { small, value: small ? "0.01" : formatted };
}

// The source delta is authoritative. Only decide whether a reader
// adding the displayed gap to the lower average needs an explanation.
export function explainRounding(rows: ResultRow[], c: Column, delta: number) {
  if (!perGame.has(c.title) || Math.abs(delta) < 0.1 || rows.length !== 2)
    return false;
  const [a, b] = rows.map(c.get);
  if (a == null || b == null) return false;
  const tenths = (v: number) => Math.sign(v) * Math.round(Math.abs(v) * 10);
  return (
    tenths(Math.min(a, b)) + tenths(Math.abs(delta)) !== tenths(Math.max(a, b))
  );
}

export function gap(
  col: Pick<Column, "fraction" | "percent" | "title">,
  delta: number | null | undefined,
) {
  if (delta == null) return "Unavailable";
  if (!delta) return "Tie";
  const rate = col.fraction || col.percent;
  const { value, small } = gapMagnitude(
    col.title,
    delta * (col.fraction ? 100 : 1),
    col.title.startsWith("Total "),
  );
  return (
    (delta < 0 ? "−" : "+") + (small ? "<" : "") + value + (rate ? " pp" : "")
  );
}
export function cardValue(r: ResultRow, c: Column) {
  return c.show(r);
}
