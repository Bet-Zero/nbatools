import type { Stage, StudyResult, StudyRow } from "./study";

// Engine arithmetic keeps exact ratios, then serializes the operands and
// result separately. Check agreement at source precision. Never replace a
// supplied value or reconstruct a missing operand from a displayed label.
export function agreesAtSource(value: number, expected: number) {
  return (
    Number.isFinite(expected) &&
    Math.abs(value - expected) <= Number.EPSILON * 8 * Math.abs(expected)
  );
}

function supplied(row: StudyRow, key: string | number) {
  if (typeof key === "number") return key;
  const v = row.values[key];
  if (
    typeof v === "number" &&
    !row.missing.includes(key) &&
    !row.evidence.uncertain_measures.includes(key) &&
    !row.evidence.value_ranges[key]
  )
    return v;
}

// Guard all projections, including tables and specialist stories. An
// uncertain input may have different feasible worlds from its output.
// Only a contradiction in a fully supplied equality invalidates the row.
export function consistentRates(
  stage: Stage,
  columns: StudyResult["columns"],
  rows: StudyRow[],
) {
  for (const { id, op, args } of stage.compute ?? []) {
    if (
      !args ||
      args.length !== 2 ||
      !(
        op === "ratio" ||
        op === "share" ||
        op === "per_minute" ||
        op === "product"
      )
    )
      continue;
    const [left, right] = args;
    const unit = columns[id]?.unit;
    if (unit) {
      if (op === "share" && unit !== "fraction") return false;
      if (
        (op === "per_minute" || op === "ratio") &&
        typeof left === "string" &&
        right === "total_minutes" &&
        columns[right]?.unit === "min"
      ) {
        const origin = columns[left]?.unit;
        if (origin && origin !== "min" && unit !== origin + "/min")
          return false;
      }
      if (op === "product") {
        const factor = typeof left === "number" ? left : right;
        const key = typeof left === "string" ? left : right;
        const rate = typeof key === "string" ? columns[key]?.unit : undefined;
        if (
          typeof factor === "number" &&
          factor > 1 &&
          Number.isInteger(factor) &&
          typeof rate === "string" &&
          rate.endsWith("/min") &&
          unit !== rate.replace(/min$/, factor + " min")
        )
          return false;
      }
    }
    for (const row of rows) {
      const value = supplied(row, id),
        a = supplied(row, left),
        b = supplied(row, right);
      if (value == null || a == null || b == null) continue;
      if (!agreesAtSource(value, op === "product" ? a * b : a / b))
        return false;
    }
  }
  return true;
}
