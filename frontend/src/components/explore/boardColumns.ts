import type {
  ColumnId,
  GameRequest,
  GameResult,
  ResultRow,
} from "../../api/search";
import catalog from "../../api/statLines.json";
import {
  metricLabel,
  percentages,
  advanced,
  rateBasis,
  matchupStat,
} from "../../lib/search";
import { valueText } from "../../lib/resultDisplay";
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

export function requestedColumns(result: GameResult): Column[] {
  const q = result.request;
  if (q.analysis) {
    const plan = q.analysis;
    const keys = plan.measures.filter(
      (k) =>
        k !== "games" || plan.measures.length === 1 || plan.rank_by === "games",
    );
    if (plan.rank_by)
      keys.unshift(...keys.splice(keys.indexOf(plan.rank_by), 1));
    return keys.map((k) => {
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
                  ? matchupStat(spec.metric)
                  : spec.unit,
        description:
          spec.unit === "fraction"
            ? definition(spec.metric, "rate")
            : spec.label,
        metric: spec.metric,
        fraction: spec.unit === "fraction",
        get: (r) => r.values?.[k],
        show: (r) => {
          const n = r.values?.[k];
          return n == null
            ? r.missing?.includes(k)
              ? "Missing"
              : "Undefined"
            : spec.unit === "fraction"
              ? (100 * n).toFixed(2) + "%"
              : n.toFixed(k === "avg_pts" ? 1 : spec.precision);
        },
      };
    });
  }
  const rate =
    ["average", "rate"].includes(q.calculation) && percentages.has(q.metric);
  return [
    {
      key: "primary",
      metric: q.metric,
      title:
        q.calculation === "record"
          ? "W–L"
          : q.calculation === "average"
            ? labels[q.metric] || result.unit
            : q.calculation === "total"
              ? matchupStat(q.metric)
              : result.unit,
      fraction: q.calculation === "record" || (rate && !advanced.has(q.metric)),
      percent: rate,
      description:
        q.calculation === "record"
          ? "Wins and losses in the selected games"
          : definition(q.metric, q.calculation),
      get: (r) => (typeof r.value === "number" ? r.value : null),
      show: (r) =>
        q.metric === "pts" &&
        q.calculation === "average" &&
        typeof r.value === "number"
          ? display(r.value, "pts")
          : valueText(result, r),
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
) {
  const q = result.request;
  const requested = requestedColumns(result).map(
    (c): Column => ({
      ...c,
      title: q.analysis
        ? titleFor(c.key as ColumnId)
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
export function gap(
  col: Pick<Column, "fraction" | "percent" | "title">,
  delta: number | null | undefined,
) {
  if (delta == null) return "Unavailable";
  if (!delta) return "Tie";
  return col.fraction || col.percent
    ? signed(delta * (col.fraction ? 100 : 1)) + " pp"
    : signed(delta, col.title === "PPG" ? 1 : 2);
}
export function cardValue(r: ResultRow, c: Column) {
  const v = c.get(r);
  return c.title === "PPG" && v != null ? display(v, "pts") : c.show(r);
}
