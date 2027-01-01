import { displayGap } from "../../lib/quantities";
import type { MatchStage, StudyResult, StudyRow } from "../../api/study";
import { seasonStart, validDate } from "../../lib/displayDates";
import {
  linkedMetrics,
  linkedValue,
  operand,
  exactOperand,
} from "./linkedMetrics";
import { linkedInterval } from "./linkedRanges";
import { satisfied } from "./linkedScope";
import { testLabel } from "../../lib/studies";

type Definition = NonNullable<ReturnType<typeof linkedMetrics>>[number];
type Side = Definition["now"];

// Source filters belong to their sample. A filter on the difference
// applies after the match. A second measure may also have to hold up
// against its counterpart, with its own units and denominator.
export function qualification(
  r: StudyResult,
  s: MatchStage,
  row: StudyRow | undefined,
  def: Definition,
) {
  const { base, now, id } = def;
  const inputs = new Map([base, now].map((side) => [side.stage.name, side]));
  const rules: Array<(from: string, to: string) => string> = [];
  for (const t of s.having ?? []) {
    if (t.column === id) {
      if (typeof t.value !== "number" || !Number.isFinite(t.value)) return;
      const interval =
        row && (row.evidence.value_ranges[id] ?? [row.values[id]]);
      if (
        interval &&
        (!interval.every((v) => satisfied(v, t.op, t.value as number)) ||
          (t.op === "ne" &&
            interval.length === 2 &&
            Number(interval[0]) < t.value &&
            Number(interval[1]) > t.value))
      )
        return;
      const caption =
        t.value === 0 && (t.op === "gt" || t.op === "lt")
          ? t.op === "gt"
            ? "Increases only"
            : "Decreases only"
          : testLabel(
              t,
              {
                [id]: def.relative
                  ? "Relative change (fraction)"
                  : def.rate
                    ? "Change (percentage points)"
                    : def.unit + " change",
              },
              s,
            );
      rules.push(() => caption);
    } else if (typeof t.value === "number") {
      if (![base, now].some((x) => t.column.startsWith(x.stage.name + ".")))
        return;
      // linkedScope checked the numeric sample requirement.
    } else {
      const lhs = operand(r, inputs, t.column),
        rhs = operand(r, inputs, t.value);
      if (
        !lhs ||
        !rhs ||
        lhs.stage === rhs.stage ||
        lhs.key !== rhs.key ||
        lhs.sourceUnit !== rhs.sourceUnit
      )
        return;
      const a = exactOperand(lhs),
        b = exactOperand(rhs);
      if (row && (!a || !b || !satisfied(a.raw, t.op, b.raw))) return;
      rules.push((from, to) =>
        lhs.stage === now.stage && t.op === "ge"
          ? lhs.unit + " held steady or rose"
          : testLabel(
              t,
              {
                [t.column]:
                  (lhs.stage === now.stage ? to : from) + " " + lhs.unit,
                [rhs.ref]:
                  (rhs.stage === now.stage ? to : from) + " " + rhs.unit,
              },
              s,
            ),
      );
    }
  }
  return rules;
}

function ranged(def: Definition, row: StudyRow) {
  const e = row.evidence;
  const allowed = new Set([
    def.id,
    def.base.ref,
    def.now.ref,
    ...[def.now, def.base].map((x) => x.stage.name + ".games"),
  ]);
  const keys = Object.keys(e.value_ranges);
  if (
    keys.length !== e.uncertain_measures.length ||
    keys.some((k) => !allowed.has(k) || !e.uncertain_measures.includes(k))
  )
    return;
  const v = linkedInterval(row, def);
  if (!v) return;
  function side(x: Side, field: NonNullable<typeof v>["base"]) {
    return {
      ...x,
      first: x.sample!.first,
      last: x.sample!.last,
      games: field.games[0],
      gameRange: field.games,
      inputs: row.rate_inputs?.[x.ref],
      value: field.value,
      detail: field.detail,
    };
  }
  return {
    ...v,
    id: def.id,
    now: side(def.now, v.now),
    base: side(def.base, v.base),
    gap: undefined,
    change: v.value + " " + v.deltaLabel,
  };
}

// Before deriving card, table and chart readings, refine coincident
// labels on the verified display objects. Never infer a tie from a label.
export function distinguishChanges(
  fields: Iterable<NonNullable<ReturnType<typeof verifiedPair>>>,
) {
  type Exact = Extract<
    NonNullable<ReturnType<typeof verifiedPair>>,
    { gap: object }
  >;
  const groups = new Map<string, Exact[]>();
  for (const v of fields) {
    if (!v.gap || v.relative || !v.gap.delta) continue;
    const group = groups.get(v.value) ?? [];
    group.push(v);
    groups.set(v.value, group);
  }
  const close = new Set<NonNullable<ReturnType<typeof verifiedPair>>>();
  for (const group of groups.values()) {
    const size = new Set(group.map((v) => v.gap.delta)).size;
    if (size < 2) continue;
    for (const pair of group) close.add(pair);
    for (const digits of [2, 3]) {
      const gaps = group.map((v) =>
        displayGap(
          v.rate ? "points" : v.now.basis,
          v.gap.delta,
          v.unit,
          v.now.value,
          v.base.value,
          digits,
          [v.now.raw, v.base.raw],
        ),
      );
      if (
        new Set(gaps.map((g) => g.signed)).size !== size ||
        gaps.some((g) => g.small)
      )
        continue;
      group.forEach((v, i) => {
        v.gap = gaps[i];
        v.value = v.gap.signed;
        v.change = v.value + " " + v.deltaLabel;
      });
      break;
    }
  }
  return close;
}

export function verifiedPair(r: StudyResult, s: MatchStage, row: StudyRow) {
  const e = row.evidence;
  if (
    !e?.eligibility_complete ||
    e.outcomes?.length ||
    !e.membership_complete ||
    row.missing?.length ||
    row.context?.empty
  )
    return;
  const def = linkedMetrics(r, s, false, row)?.[0];
  if (!def || !def.now.scope.id) return;
  for (const { stage, sample } of [def.base, def.now]) {
    const year = seasonStart(stage.season);
    if (
      stage.window ||
      !sample ||
      !year ||
      ![sample.first, sample.last].every(
        (d) => validDate(d) && [year, year + 1].includes(Number(d.slice(0, 4))),
      )
    )
      return;
  }
  const rules = qualification(r, s, row, def);
  if (!rules) return;
  if (e.uncertain_measures.length || Object.keys(e.value_ranges).length) {
    if (r.complete || "ratio" in def.now) return;
    const field = ranged(def, row);
    return field ? { ...field, rules } : undefined;
  }
  const field = linkedValue(def, row);
  if (!field?.gap || field.explanation || field.direction) return;
  return { ...field, rules };
}
