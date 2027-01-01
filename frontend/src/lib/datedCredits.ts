import type { ColumnId, Game, Metric, ResultRow } from "../api/search";
import type { StudyRow, GameStage, Source } from "../api/study";
import catalog from "../api/statLines.json";
import { matchupStat } from "./search";
import { gameStat } from "./resultDisplay";
import { gameValue } from "./gameOrder";
import { studyTeam } from "./studyTeams";

// Opponent is an optional attribute of the very same performance. It
// cannot turn a dated box line into multiple comparison populations.
export function dateKeys(
  by: readonly string[],
  subject: string,
  includeClub = false,
) {
  return (
    by.length === new Set(by).size &&
    by.includes(subject) &&
    by.includes("game") &&
    by.every(
      (k) =>
        k === subject ||
        k === "game" ||
        k === "opponent" ||
        (includeClub && k === "team"),
    )
  );
}

export function windowExtent(q: GameStage) {
  const w = q.window;
  if (
    !w ||
    (w.mode !== "first" && w.mode !== "last") ||
    !w.size ||
    !Number.isSafeInteger(w.size) ||
    w.size < 1 ||
    w.max_gap != null ||
    w.after?.some((s) => "last" in s) ||
    q.steps?.some((s) => "last" in s)
  )
    return;
  return { mode: w.mode, size: w.size };
}

// A dated performance list cannot infer a career start or which
// appearances were removed by an age test from the visible dates.
export function fixedWindow(q: GameStage) {
  const w = q.window;
  if (w?.reset === "career" || w?.min_age != null || w?.max_age != null) return;
  return windowExtent(q);
}

export function appearanceWindow(q: GameStage) {
  const w = q.window;
  if ((w?.clock && w.clock !== "appearance") || w?.after?.length) return;
  return fixedWindow(q);
}

export function gameOpponent(id: unknown, q: Source, label?: unknown) {
  if (typeof id !== "number" || !Number.isSafeInteger(id)) return;
  const code = studyTeam(id, q);
  if (typeof label === "string" && label)
    return !code || code.split("/").includes(label) ? label : undefined;
  return code && !code.includes("/") ? code : undefined;
}

const credits = new Set([
  "pts",
  "ast",
  "reb",
  "oreb",
  "dreb",
  "stl",
  "blk",
  "tov",
  "pf",
  "fgm",
  "fg3m",
  "ftm",
  "fga",
  "fg3a",
  "fta",
]);

function field(name: string, period?: string | null) {
  const key = name as ColumnId,
    stat = catalog[key];
  if (!stat) return;
  const metric = stat.metric as Metric;
  const shooting = ["fg_pct", "fg3_pct", "ft_pct"].includes(metric);
  const calculation = stat.calculation;
  if (
    shooting
      ? stat.unit !== "fraction"
      : !credits.has(metric) ||
        (calculation !== "average" && calculation !== "total")
  )
    return;
  const unit = shooting ? stat.label : matchupStat(metric);
  const pair = metric.replace(/_pct$/, "");
  return {
    key,
    metric,
    shooting,
    unit,
    label: [period, unit].filter(Boolean).join(" "),
    made: pair + "m",
    attempted: pair + "a",
    calculation: shooting
      ? ("rate" as const)
      : calculation === "average"
        ? ("average" as const)
        : ("total" as const),
  };
}

export type DatedField = NonNullable<ReturnType<typeof field>>;
type Row = ResultRow | StudyRow;

export function shotDetail(
  m: number | null | undefined,
  a: number | null | undefined,
  separator = "/",
) {
  return a == null || m == null
    ? undefined
    : a
      ? m + separator + a
      : "No attempts";
}

export function readCredit(row: Row, f: DatedField) {
  const raw = row.values?.[f.key];
  const [numerator, denominator] = row.rate_inputs?.[f.key] ?? [];
  const value = typeof raw === "number" ? raw : null;
  return {
    raw: value,
    text: gameStat(f.metric, value),
    numerator,
    denominator,
    detail: f.shooting ? shotDetail(numerator, denominator) : undefined,
  };
}

// Validate all named outputs, even when the makes and attempts will lie
// under their rate. A missing shot denominator and a known 0/0 differ.
export function datedFields(keys: readonly string[], period?: string | null) {
  const all = keys.map((k) => field(k, period));
  if (
    !all.length ||
    !all.every((x): x is DatedField => !!x) ||
    new Set(all.map((f) => f.metric)).size !== all.length
  )
    return;
  const rates = all.filter((f) => f.shooting);
  const fields = all.filter(
    (f) => !rates.some((t) => f.metric === t.made || f.metric === t.attempted),
  );
  function valid(row: Row, g?: Game) {
    const from = (metric: string) => {
      const part = all.find((x) => x?.metric === metric);
      if (part) return row.values?.[part.key];
    };
    const totals = "sample" in row ? row.sample.totals : undefined;
    return all.every((f) => {
      if (
        !f ||
        row.missing?.includes(f.key) ||
        row.evidence?.value_ranges?.[f.key]
      )
        return false;
      const v = row.values?.[f.key];
      if (!f.shooting)
        return (
          typeof v === "number" &&
          Number.isSafeInteger(v) &&
          v >= 0 &&
          (!totals || totals[f.metric] === v) &&
          (!g || gameValue(g, f.metric) === v)
        );
      const [m, a] = row.rate_inputs?.[f.key] ?? [];
      return (
        m != null &&
        a != null &&
        Number.isSafeInteger(m) &&
        Number.isSafeInteger(a) &&
        m >= 0 &&
        a >= m &&
        v === (a ? m / a : null) &&
        [
          [f.made, m],
          [f.attempted, a],
        ].every(([stat, n]) => {
          const k = String(stat),
            named = from(k);
          return (
            (named === undefined || named === n) &&
            (totals?.[k] == null || totals[k] === n) &&
            (!g || g.stats?.[k] === n)
          );
        })
      );
    });
  }
  return { fields, valid };
}
