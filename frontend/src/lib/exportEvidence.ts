import { primaryMeasure } from "./statLines";
import { groupSubject } from "./resultDisplay";
import type { ColumnId, GameResult, ResultRow } from "../api/search";

/** A legacy stat line can have a verified-only value even when alternative
 * histories change that value. Expose the verified subset separately without
 * changing the live response, unresolved bounds or any fixed measurements. */
export type FileRow = ResultRow & {
  sample_basis?: "Verified records only";
  verified_only?: Record<string, number>;
};

export function fileRow(result: GameResult, row: ResultRow): FileRow {
  const heading = !row.group?.game && groupSubject(row);
  if (heading && row.label && heading !== row.label)
    row = { ...row, label: heading };
  const e = row.evidence;
  if (!e) return row;
  const next: FileRow = { ...row };
  if (!e.sample_complete) next.sample_basis = "Verified records only";
  const verified: Record<string, number> = {};
  function separate(key: string, value: number | null | undefined) {
    if (value != null) verified[key] = value;
    return null;
  }
  if (row.rank != null && result.request.rank && e.position_complete === false)
    next.rank = null;
  if (row.rank != null && result.request.rank && e.ties_complete === false)
    next.tied = null;
  const unknown = new Set(e.uncertain_measures);
  if (!unknown.size && !Object.keys(e.rate_ranges ?? {}).length) return next;
  const primary = primaryMeasure(result);
  // A raw sample is still available as verified evidence in JSON. Its
  // counts must not reappear as settled fields in a flat export.
  for (const k of ["games", "wins", "losses"] as const) {
    if (unknown.has(k) && row.values?.[k] === undefined)
      separate(k, row.sample[k]);
  }
  const sample = { ...row.sample };
  next.sample = sample;
  if (primary && unknown.has(primary)) {
    if (typeof row.value === "number")
      next.value = separate("value", row.value);
    if (row.answer_value != null)
      next.answer_value = separate("answer_value", row.answer_value);
    if (
      result.request.calculation === "average" ||
      result.request.calculation === "rate"
    )
      sample.average = separate("average", sample.average);
    if (result.request.calculation === "total") {
      sample.total = separate("total", sample.total);
      // An event's supporting average is derived from the same open
      // total. Keep the raw box under the explicitly marked sample.
      if (primary === "primary") {
        sample.average = separate("average", sample.average);
        next.sample_basis = "Verified records only";
      }
    }
  }
  if (row.values) {
    next.values = { ...row.values };
    for (const key of Object.keys(row.values) as ColumnId[]) {
      if (unknown.has(key)) next.values[key] = separate(key, row.values[key]);
    }
  }
  // A known numerator can survive an uncertain number of attempts. If no
  // independent input bounds exist, retain both counts as verified-only.
  const variable = (key: string, i: number) => {
    const limits = e.rate_ranges?.[key];
    return limits ? !!limits[i] : unknown.has(key);
  };
  if (row.rate_inputs) {
    next.rate_inputs = { ...row.rate_inputs };
    for (const k of Object.keys(row.rate_inputs) as ColumnId[]) {
      const pair = row.rate_inputs[k]!;
      next.rate_inputs[k] = [
        variable(k, 0) ? separate(k + "_numerator", pair[0]) : pair[0],
        variable(k, 1) ? separate(k + "_denominator", pair[1]) : pair[1],
      ];
    }
  }
  const key = primary ?? result.request.metric;
  if (sample.numerator != null && variable(key, 0))
    sample.numerator = separate("numerator", sample.numerator);
  if (sample.denominator != null && variable(key, 1))
    sample.denominator = separate("denominator", sample.denominator);
  if (Object.keys(verified).length) next.verified_only = verified;
  return next;
}
