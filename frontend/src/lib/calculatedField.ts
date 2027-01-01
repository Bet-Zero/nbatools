import type { Stage, StudyResult, StudyRow } from "../api/study";
import type { ColumnId } from "../api/search";
import { boxUnit, perGameLabels } from "../api/metricTerms";
import catalog from "../api/statLines.json";
import { studyScoreField } from "./scoreField";

// An ID assigned by a study is not a unit. Trace the typed operands
// even if a formula shadows a familiar stat name. The returned value is
// always the engine's value. The identity checks can only reject one.
type Operand = {
  caption: string;
  metrics: ReadonlySet<string>;
  duplicate?: string;
  unit: string;
  read: (x: StudyRow) => number | undefined;
};
function number(x: StudyRow, key: string) {
  const n = x.values[key],
    e = x.evidence;
  if (
    typeof n === "number" &&
    Number.isFinite(n) &&
    !x.missing?.includes(key) &&
    !e.uncertain_measures.includes(key) &&
    !e.value_ranges?.[key]
  )
    return n;
}
export function calculatedField(
  s: Stage,
  key: string,
  columns: StudyResult["columns"],
  formulas = s.compute,
) {
  if (
    s.kind !== "games" ||
    s.period ||
    s.shots ||
    (s.basis && s.basis !== "game") ||
    !formulas?.length
  )
    return;
  const game = s;
  const visited = new Map<string, Operand | undefined>();
  function input(id: number | string): Operand | undefined {
    if (typeof id === "number")
      return Number.isFinite(id)
        ? {
            caption: String(id),
            metrics: new Set<string>(),
            unit: "",
            read: () => id,
          }
        : undefined;
    const col = columns[id];
    if (!col) return;
    if (!game.measures.includes(id)) return expression(id);
    const stat = catalog[id as ColumnId],
      score = studyScoreField(game, id, col);
    const caption =
      score?.label ??
      (stat?.unit === col.unit && stat.calculation === "average"
        ? (perGameLabels[stat.metric] ?? stat.label)
        : stat?.unit === col.unit && stat.calculation === "total"
          ? boxUnit(stat.unit)
          : undefined);
    if (!caption) return;
    const metric = score?.metric ?? stat?.metric;
    if (!metric) return;
    return {
      caption,
      metrics: new Set([metric]),
      unit: col.unit,
      read: (x) => number(x, id),
    };
  }
  function expression(k: string): Operand | undefined {
    if (visited.has(k)) return visited.get(k);
    const f = formulas?.find((c) => c.id === k),
      col = columns[k];
    if (!f || !col || f.args?.length !== 2 || game.measures.includes(k)) return;
    visited.set(k, undefined);
    const [u, v] = f.args;
    const a = input(u),
      b = input(v);
    if (!a || !b || (!a.unit && !b.unit)) return;
    const { unit } = col;
    if (
      f.op === "difference" &&
      (!a.unit ||
        a.unit !== unit ||
        (b.unit && b.unit !== unit) ||
        col.denominator != null)
    )
      return;
    if (
      f.op === "share" &&
      (!a.unit ||
        a.unit !== b.unit ||
        unit !== "fraction" ||
        col.denominator !== v)
    )
      return;
    if (
      f.op === "ratio" &&
      (!a.unit ||
        !b.unit ||
        unit !== a.unit + "/" + b.unit ||
        col.denominator !== v)
    )
      return;
    if (f.op !== "difference" && f.op !== "share" && f.op !== "ratio") return;
    const left =
      typeof u === "string" &&
      !game.measures.includes(u) &&
      a.caption !== a.unit
        ? "(" + a.caption + ")"
        : a.caption;
    const right =
      typeof v === "string" && !game.measures.includes(v)
        ? "(" + b.caption + ")"
        : b.caption;
    const caption =
      f.op === "difference"
        ? v === 0
          ? a.caption
          : left + " − " + right
        : f.op === "share"
          ? left + " share of " + right
          : left + "/" + right;
    // At one sample grain a margin is already team points minus
    // opponent points. Never infer equivalence from matching values.
    const duplicate =
      f.op === "difference" &&
      typeof u === "string" &&
      typeof v === "string" &&
      game.measures.includes(u) &&
      game.measures.includes(v)
        ? ["avg", "total"].find(
            (p) => u === p + "_team_pts" && v === p + "_opp_pts",
          )
        : undefined;
    const result: Operand = {
      caption,
      metrics: new Set([...a.metrics, ...b.metrics]),
      duplicate: duplicate && duplicate + "_margin",
      unit,
      read: (x) => {
        const p = a.read(x),
          q = b.read(x),
          n = number(x, k);
        if (
          p == null ||
          q == null ||
          n == null ||
          (f.op !== "difference" && q <= 0)
        )
          return;
        const want = f.op === "difference" ? p - q : p / q;
        if (
          Number.isFinite(want) &&
          Math.abs(want - n) <= 1e-12 * Math.max(1, Math.abs(want))
        )
          return n;
      },
    };
    visited.set(k, result);
    return result;
  }
  return expression(key);
}
