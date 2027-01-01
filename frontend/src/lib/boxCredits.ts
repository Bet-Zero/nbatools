import type { Stage } from "../api/study";
import { metricLabels, type ColumnId, type Metric } from "../api/search";
import catalog from "../api/statLines.json";

// The engine canonicalizes sums of distinct box credits in this order.
// Follow typed arguments, including intermediate sums. The calculation
// name, execution order and operand order carry no basketball meaning.
const order = ["PTS", "REB", "AST", "STL", "BLK"];
export function boxCredits(stage: Stage, id: string, compute = stage.compute) {
  if (
    stage.kind !== "games" ||
    stage.period ||
    (stage.basis && stage.basis !== "game")
  )
    return;
  const { measures } = stage;
  const seen = new Set<string>();
  const credits = new Map<string, string>();
  const inputs: string[] = [];
  let basis: "average" | "total" | undefined;
  function collect(key: string | number): boolean {
    if (typeof key !== "string" || seen.has(key)) return false;
    seen.add(key);
    if (!measures.includes(key)) {
      const f = compute?.find((c) => c.id === key);
      return f?.op === "sum" && f.args?.length === 2 && f.args.every(collect);
    }
    const stat = catalog[key as ColumnId];
    const kind = stat?.calculation;
    if ((kind !== "total" && kind !== "average") || (basis && basis !== kind))
      return false;
    basis = kind;
    const unit = stat.unit.replace(/\/G$/, "");
    if (
      !order.includes(unit) ||
      credits.has(unit) ||
      (kind === "average") !== stat.unit.endsWith("/G")
    )
      return false;
    inputs.push(key);
    credits.set(unit, metricLabels[stat.metric as Metric].toLowerCase());
    return true;
  }
  if (!collect(id) || credits.size < 2) return;
  const units = order.filter((k) => credits.has(k));
  const list = units.join("+");
  return {
    basis,
    inputs,
    unit: basis === "average" ? "(" + list + ")/G" : list,
    name:
      "combined " +
      new Intl.ListFormat("en").format(units.map((k) => credits.get(k)!)),
  };
}
