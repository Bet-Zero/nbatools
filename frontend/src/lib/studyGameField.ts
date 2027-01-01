import catalog from "../api/statLines.json";
import studyMeasures from "../api/studyMeasures.json";
import { matchupStat } from "./search";
import type { Basis } from "./quantities";
import type { GameStage, StudyResult, StudyRow } from "../api/study";
import { declaredScoreField } from "./scoreField";

// In study responses, these are credits on an appearance, outside
// the box score. Age is in completed years. Gap is measured between
// selected dates, not days of rest in the team's schedule.
export function dateCredit(metric: string) {
  if (metric === "age")
    return {
      log: "Age",
      title: "Age in years",
      label: "Avg age (years)",
      phrase: "average age",
      unit: "year",
    };
  if (metric === "gap")
    return {
      log: "Gap (days)",
      title: "Days since previous selected game",
      phrase: "average gap",
      unit: "day",
      label: "Avg gap (days)",
    };
}
// These are operations on the same recorded box field. Distinguish a
// requested median and population spread from a scoring average or a
// formula that happens to be given one of these local names.
export function distribution(basis: Basis) {
  return basis === "median" || basis === "deviation";
}
function distributionField(s: GameStage, key: string) {
  if (!Object.hasOwn(studyMeasures, key)) return;
  const [op, ...parts] = key.split("_");
  if (op !== "sd" && op !== "median") return;
  const metric = parts.join("_");
  const spec = catalog[("total_" + metric) as keyof typeof catalog];
  if (!spec || spec.metric !== metric) return;
  const period = s.period;
  const part =
    period === "quarters" ? "Q" : period === "halves" ? "Half" : period;
  const name = [part, matchupStat(metric)].filter(Boolean).join(" ");
  return {
    metric,
    basis: op === "sd" ? ("deviation" as const) : ("median" as const),
    unit: spec.unit,
    denominator: op === "sd" ? "games" : null,
    label: op === "sd" ? name + " SD" : "Median " + name,
  };
}
// A summary has the output unit and its own weight, not the input
// denominator. Both contracts still use the same declared game credit.
export function gameFieldSpec(s: GameStage, key: string) {
  if (
    !s.measures?.includes(key) ||
    s.compute?.some((f) => f.id === key) ||
    (s.basis && s.basis !== "game") ||
    s.shots
  )
    return;
  if (key !== "avg_age" && key !== "avg_gap")
    return declaredScoreField(s, key) ?? distributionField(s, key);
  const age = key === "avg_age";
  if (age && s.subject === "team") return;
  const metric = age ? "age" : "gap";
  return {
    metric,
    label: dateCredit(metric)!.label,
    unit: age ? "years" : "days",
    denominator: age ? "games" : "intervals",
    basis: "average" as const,
  };
}

export function studyGameField(
  s: GameStage,
  key: string,
  columns: StudyResult["columns"],
) {
  const col = columns[key];
  const spec = col && gameFieldSpec(s, key);
  if (
    spec &&
    col.unit === spec.unit &&
    (col.denominator ?? null) === spec.denominator &&
    (key !== "avg_gap" || columns.intervals?.unit === "intervals")
  )
    return spec;
}
// A split can contain a predecessor outside the displayed group. Even
// one game can contribute an interval. Never infer a count from GP.
export function gapIntervals(row: StudyRow) {
  const { intervals, games, avg_gap } = row.values;
  const uncertain = ["intervals", "avg_gap", "games"].some(
    (k) =>
      row.missing.includes(k) ||
      row.evidence?.uncertain_measures.includes(k) ||
      row.evidence?.value_ranges?.[k] ||
      row.evidence?.rate_ranges?.[k]?.some(Boolean),
  );
  if (
    uncertain ||
    typeof intervals !== "number" ||
    !Number.isSafeInteger(intervals) ||
    intervals < 0 ||
    typeof games !== "number" ||
    !Number.isSafeInteger(games) ||
    games <= 0 ||
    intervals > games
  )
    return;
  if (!intervals) return avg_gap === null ? 0 : undefined;
  if (typeof avg_gap === "number" && avg_gap >= 0 && Number.isFinite(avg_gap))
    return intervals;
}

export function dateDifference(metric: string, number: string) {
  const field = dateCredit(metric);
  if (field)
    return (
      number +
      " " +
      field.unit +
      (Number(number) === 1 ? "" : "s") +
      (metric === "gap" ? " longer" : " higher")
    );
}
