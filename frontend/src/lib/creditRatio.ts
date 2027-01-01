import type { Stage, StudyResult, StudyRow } from "../api/study";
import { boxUnit, creditNoun, credits, totalUnits } from "../api/metricTerms";
import catalog from "../api/statLines.json";
import type { ColumnId } from "../api/search";
import { amount } from "./resultDisplay";

function boxTotal(key: string, ref: string, columns: StudyResult["columns"]) {
  const item = catalog[key as ColumnId],
    m = item?.metric;
  if (
    !m ||
    item?.calculation !== "total" ||
    !credits[m] ||
    totalUnits[m] !== columns[ref]?.unit
  )
    return;
  return { key: ref, name: credits[m], unit: totalUnits[m] };
}
// A ratio of two totals is not the average of game ratios. Establish
// units from the selected credits, never from an author-supplied alias.
export function creditRatio(
  stage: Stage,
  key: string,
  columns: StudyResult["columns"],
  formulas = stage.compute,
  prefix = "",
) {
  if (
    stage.kind !== "games" ||
    stage.shots ||
    (stage.basis && stage.basis !== "game")
  )
    return;
  const formula = formulas?.find((f) => f.id === key);
  if (
    !formula ||
    formula.args?.length !== 2 ||
    (formula.op !== "share" && formula.op !== "ratio")
  )
    return;
  const [topKey, bottomKey] = formula.args;
  if (
    typeof topKey !== "string" ||
    typeof bottomKey !== "string" ||
    !topKey.startsWith(prefix) ||
    !bottomKey.startsWith(prefix)
  )
    return;
  const a = topKey.slice(prefix.length),
    b = bottomKey.slice(prefix.length);
  if (
    a === b ||
    !stage.measures.includes(a) ||
    !stage.measures.includes(b) ||
    b === "total_minutes"
  )
    return;
  const top = boxTotal(a, topKey, columns);
  const col = columns[key];
  if (
    !top ||
    !col ||
    (col.denominator != null && col.denominator !== bottomKey)
  )
    return;
  const share = formula.op === "share";
  const team =
    a === "total_pts" &&
    b === "total_team_pts" &&
    stage.subject !== "team" &&
    columns[bottomKey]?.unit === "PTS";
  const bottom = team
    ? { key: bottomKey, name: "team points", unit: "team PTS" }
    : boxTotal(b, bottomKey, columns);
  if (
    !bottom ||
    (share && !team) ||
    col.unit !==
      (share ? "fraction" : team ? "ratio" : top.unit + "/" + bottom.unit)
  )
    return;
  const denominator = creditNoun(bottom.name, 1);
  const label = share
    ? "Team scoring share"
    : boxUnit(top.unit + "/" + bottom.unit);
  const phrase = share
    ? "share of team points"
    : top.name + " per " + denominator;
  return { key, top, bottom, share, label, phrase, denominator };
}
export type CreditRatio = NonNullable<ReturnType<typeof creditRatio>>;

export function ratioInputs(row: StudyRow, ratio: CreditRatio) {
  const keys = [ratio.top.key, ratio.bottom.key, ratio.key];
  if (
    keys.some(
      (k) =>
        row.missing.includes(k) ||
        row.evidence.uncertain_measures.includes(k) ||
        row.evidence.value_ranges?.[k],
    )
  )
    return;
  const [a, b, value] = keys.map((k) => row.values[k]);
  if (
    typeof a !== "number" ||
    typeof b !== "number" ||
    typeof value !== "number" ||
    ![a, b, value].every(Number.isFinite) ||
    a < 0 ||
    b <= 0 ||
    (ratio.share && a > b) ||
    Math.abs(value - a / b) > 1e-12 * Math.max(1, Math.abs(value))
  )
    return;
  return [a, b] as const;
}
export function ratioPhrase(r: CreditRatio, quantity: string) {
  return creditNoun(r.top.name, Number(quantity)) + " per " + r.denominator;
}
export function ratioEvidence(
  r: CreditRatio,
  a: number,
  b: number,
  short = false,
) {
  if (r.share) return amount(a) + " of " + amount(b) + " team points";
  const credit = (x: CreditRatio["top"], v: number) =>
    amount(v) + " " + (short ? boxUnit(x.unit) : creditNoun(x.name, v));
  return credit(r.top, a) + (short ? " · " : " and ") + credit(r.bottom, b);
}

// Outcomes couple the two inputs. Use their separate intervals to reject
// impossible metadata only. The displayed interval must be the one returned
// for the result, never a quotient of independent high and low totals.
export function boundedRatio(row: StudyRow, ratio: CreditRatio) {
  const { value_ranges: limits, uncertain_measures: open } = row.evidence;
  function interval(key: string) {
    if (row.missing.includes(key)) return;
    const value = row.values[key];
    if (!open.includes(key))
      return !limits[key] && typeof value === "number" && Number.isFinite(value)
        ? [value, value]
        : undefined;
    const span = limits[key];
    if (
      !span ||
      span.length !== 2 ||
      !span.every(Number.isFinite) ||
      typeof span[0] !== "number" ||
      typeof span[1] !== "number" ||
      span[0] > span[1] ||
      (value != null &&
        !(typeof value === "number" && span[0] <= value && value <= span[1]))
    )
      return;
    return [span[0], span[1]];
  }
  const top = interval(ratio.top.key),
    bottom = interval(ratio.bottom.key),
    result = interval(ratio.key);
  return !!(
    top &&
    bottom &&
    result &&
    open.includes(ratio.key) &&
    top[0] >= 0 &&
    bottom[0] > 0 &&
    result[0] >= 0 &&
    result[0] < result[1] &&
    (!ratio.share || result[1] <= 1) &&
    top[0] / bottom[1] <= result[0] + 1e-12 &&
    top[1] / bottom[0] >= result[1] - 1e-12
  );
}
