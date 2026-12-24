import type { Identity, StudyResult } from "../api/study";
import { readable } from "./studies";
export function name(row: Identity) {
  return (
    Object.entries(row.labels)
      .map(([key, value]) => {
        if (key === "period_result") return "Period " + value;
        if (key === "outcome" && "period_result" in row.labels)
          return "Final " + value;
        if (key === "passer") return "Passer " + value;
        return value;
      })
      .join(" · ") || "All groups"
  );
}
export function columnLabel(result: StudyResult, key: string) {
  const names = key.split(".");
  const id = names.pop()!;
  const label = result.columns[key].label;
  return [
    ...names,
    label === id ? readable(id) : label.replace(/per Q$/, "per quarter"),
  ].join(" · ");
}
export function format(
  v: number | string | null,
  unit: string,
  precision: number,
) {
  if (v === null) return "—";
  if (typeof v === "string") return v;
  if (unit === "fraction" || unit === "relative change")
    return (v * 100).toFixed(2) + "%";
  if (unit === "percentage points") return v.toFixed(2) + " pp";
  return v.toLocaleString("en-US", { maximumFractionDigits: precision });
}
