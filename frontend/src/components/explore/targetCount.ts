import { testLabel } from "../../lib/studies";
import type { GameStage, StudyRow, Test } from "../../api/study";
import type { Facts } from "./answer";
import type { Measure } from "./answerMeasures";
import { studyHeader } from "./studyCard";
import { satisfied } from "./linkedScope";

// Only promote an exact count if the inputs for every comparison
// are in the same returned group. A displayed average can round up.
export function confirmedTargets(
  s: GameStage,
  row: StudyRow,
  key: string,
  targets: Test[],
) {
  function read(k: string) {
    const v = row.values[k];
    if (
      (s.measures.includes(k) || k === "games") &&
      typeof v === "number" &&
      Number.isFinite(v) &&
      !row.missing.includes(k) &&
      !row.evidence.uncertain_measures.includes(k) &&
      !row.evidence.value_ranges[k]
    )
      return v;
  }
  let n = 0;
  for (const t of targets) {
    const v = read(t.column),
      limit = typeof t.value === "number" ? t.value : read(t.value);
    if (v == null || limit == null || !Number.isFinite(limit)) return false;
    if (satisfied(v, t.op, limit)) n++;
  }
  return n === row.values[key];
}

export function targetLabels(a: Facts, c: Measure) {
  const r = a.source,
    s = a.scope;
  if (!c.targets?.length || !("view" in r) || !s || !("kind" in s)) return;
  const keys = c.targets.flatMap((t) =>
    typeof t.value === "number" ? [t.column] : [t.column, t.value],
  );
  const labels = Object.fromEntries(
    keys
      .filter((k) => Object.hasOwn(r.columns, k))
      .map((k) => [k, studyHeader(r, k, true, a.outputs).label]),
  );
  return c.targets.map((t) => testLabel(t, labels, s)).join(", ");
}
