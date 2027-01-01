import { verifiedRate } from "./quantities";
import type { ResultRow, Step } from "../api/search";
import type { SearchResult, StudyRow, Test } from "../api/study";
import catalog from "../api/statLines.json";
import { amount } from "./resultDisplay";
import { attemptField, floorLabels } from "./statLines";

const labels = { fga: "FGA", fg3a: "3PA", fta: "FTA" };
type Row = ResultRow | StudyRow;
type Shot = "fg_pct" | "fg3_pct" | "ft_pct" | "efg_pct" | "ts_pct" | "fta_rate";

// This is a ratio of two counts of attempts, not an accuracy. A
// player can have more free throws than field goal attempts, or none
// of the latter. Keep the two counts on an undefined rate as well.
export function freeThrowRate(
  pair: readonly (number | null | undefined)[] | undefined,
  value: number | null,
) {
  if (!pair || pair.length !== 2) return;
  const [fta, fga] = pair;
  if (
    fta == null ||
    fga == null ||
    !Number.isSafeInteger(fta) ||
    !Number.isSafeInteger(fga) ||
    fta < 0 ||
    fga < 0 ||
    (fga === 0 ? value !== null : fta / fga !== value)
  )
    return;
  return amount(fta) + " FTA · " + amount(fga) + " FGA";
}

export function noAttemptsLabel(metric: string) {
  return metric === "fta_rate" ? "No FGA" : "No attempts";
}

export function efficiency(key: string): key is "ts_pct" | "efg_pct" {
  return key === "ts_pct" || key === "efg_pct";
}

export function efficiencyLabel(key: "ts_pct" | "efg_pct") {
  return key === "ts_pct"
    ? "a true shooting percentage"
    : "an effective field goal percentage";
}

export function isShooting(key: string | undefined): key is Shot {
  return key === "ts_pct" || !!(key && attemptField(key));
}

function ranked(data: SearchResult) {
  if (data.drill != null) return;
  if ("view" in data) {
    const stage = data.request.stages.find((s) => s.name === data.view);
    if (stage?.kind !== "games" || !stage.rank) return;
    return { ...stage, key: stage.rank.column };
  }
  const q = data.request;
  if (!q.rank) return;
  const key = q.analysis
    ? (q.analysis.rank_by ?? q.analysis.measures[0])
    : q.calculation === "rate"
      ? q.metric
      : undefined;
  return { ...q.analysis, key, steps: q.steps, attempts: q.min_attempts };
}

// A games floor, or a floor for another shot type, does not protect a
// percentage leaderboard against very small denominators.
function volumeFilter(
  fields: string[],
  steps?: Step[],
  having?: Test[],
): boolean {
  // A team or opponent can meet its own threshold in a game where
  // the subject never shoots. With alternatives, every path matters.
  function excludesZero(s: Step, negated = false): boolean {
    if ("op" in s) {
      if (s.op === "not")
        return (
          s.conditions.length === 1 && excludesZero(s.conditions[0], !negated)
        );
      const all = (s.op === "or") !== negated;
      return (
        s.conditions.length > 0 &&
        s.conditions[all ? "every" : "some"]((c) => excludesZero(c, negated))
      );
    }
    if (
      !("stat" in s) ||
      (s.owner && s.owner !== "subject") ||
      !fields.includes(s.stat)
    )
      return false;
    const lower = s.min_value;
    if (!negated)
      return lower != null && (lower > 0 || (lower === 0 && !!s.strict_min));
    const upper = s.max_value;
    return (
      (lower == null || lower < 0 || (lower === 0 && !s.strict_min)) &&
      upper != null &&
      (upper > 0 || (upper === 0 && !s.strict_max))
    );
  }
  return !!(
    steps?.some((s) => excludesZero(s)) ||
    having?.some(
      ({ column, op, value }) =>
        fields.includes(column.replace(/^(total|avg)_/, "")) &&
        typeof value === "number" &&
        ((op === "gt" && value >= 0) ||
          ((op === "ge" || op === "eq") && value > 0) ||
          (op === "ne" && value === 0)),
    )
  );
}

// Evidence can be absent on older responses. Only veto a claim when
// the supplied figures conflict. Never manufacture missing attempts
// by dividing a score by its percentage.
export function conflictingShots(
  row: Row,
  key: Shot,
  raw: number | null,
  inputs?: readonly (number | null | undefined)[],
) {
  const [a, b] = inputs ?? [];
  if (a == null || b == null) return false;
  // A 0/0 is a positive claim about the denominator. Check it against
  // separately supplied makes and attempts even without a defined rate.
  if (raw == null && b !== 0) return false;
  if (raw != null && !verifiedRate(key, raw, inputs)) return true;
  const total = (stat: string) => {
    const n =
      "sample" in row ? row.sample.totals?.[stat] : row.values["total_" + stat];
    if (
      typeof n === "number" &&
      !row.evidence?.uncertain_measures.includes("total_" + stat)
    )
      return n;
  };
  const fga = total("fga"),
    fta = total("fta");
  if (key === "ts_pct") {
    const points = total("pts");
    if (!Number.isSafeInteger(a) || (points != null && points !== a))
      return true;
    const weighted = 2 * ((fga ?? 0) + 0.44 * (fta ?? 0));
    return (
      (weighted > b || (fga != null && fta != null)) &&
      Math.abs(weighted - b) > Number.EPSILON * 8 * b
    );
  }
  const attempts = total(attemptField(key)!);
  if (attempts != null && attempts !== b) return true;
  if (key === "efg_pct") {
    const made = total("fgm"),
      threes = total("fg3m");
    return made != null && threes != null && a !== made + threes / 2;
  }
  const numerator = total(
    key === "fta_rate"
      ? "fta"
      : key === "ft_pct"
        ? "ftm"
        : key === "fg3_pct"
          ? "fg3m"
          : "fgm",
  );
  return numerator != null && a !== numerator;
}

export function shootingInputs(row: Row, key: Shot) {
  const simple = "sample" in row && !row.rate_inputs;
  const pair = simple
    ? [row.sample.numerator, row.sample.denominator]
    : row.rate_inputs?.[key];
  const evidence = row.evidence;
  const uncertain = evidence?.uncertain_measures.includes(key);
  // Game rows retain actual verified totals even when no final volume
  // can be bounded. A study may have no point value at all.
  if (
    "sample" in row &&
    row.evidence?.sample_complete === false &&
    !row.evidence.rate_ranges?.[key]?.some(Boolean) &&
    (key === "fg_pct" || key === "fg3_pct" || key === "ft_pct") &&
    pair?.length === 2 &&
    pair[0] != null &&
    pair[1] != null &&
    pair[1] > 0
  ) {
    const v = simple ? row.value : row.values?.[key];
    if (typeof v === "number" && !conflictingShots(row, key, v, pair))
      return {
        volume: amount(pair[1]) + " verified " + labels[attemptField(key)!],
        basis:
          amount(pair[0]) +
          " of " +
          amount(pair[1]) +
          " verified " +
          (pair[1] === 1 ? "attempt" : "attempts"),
      };
  }
  const input = (i: number) => {
    const range = evidence?.rate_ranges?.[key]?.[i];
    if (range)
      return range[0] === range[1]
        ? amount(range[0])
        : range.map(amount).join("–");
    return !uncertain && pair?.[i] != null ? amount(pair[i]) : undefined;
  };
  const num = input(0),
    den = input(1);
  if (key === "ts_pct") {
    // Its denominator is 2 × (FGA + 0.44 × FTA), never a shot count.
    const total = (stat: "fga" | "fta") => {
      const value =
        "sample" in row
          ? row.sample.totals?.[stat]
          : row.values["total_" + stat];
      if (
        uncertain ||
        evidence?.uncertain_measures.includes("total_" + stat) ||
        typeof value !== "number"
      )
        return;
      return amount(value) + " " + labels[stat];
    };
    const volume =
      [total("fga"), total("fta")].filter(Boolean).join(" · ") ||
      "Attempts unavailable";
    const basis = [
      num && num + " PTS",
      volume,
      den && volume === "Attempts unavailable" && den + " weighted denominator",
    ]
      .filter(Boolean)
      .join(" · ");
    return { basis, volume };
  }
  const field = attemptField(key)!;
  const volume =
    den == null ? "Attempts unavailable" : den + " " + labels[field];
  if (den === "0")
    return {
      volume,
      basis: key === "fta_rate" ? "No field goal attempts" : "No attempts",
    };
  if (num == null || den == null) return { volume, basis: volume };
  const basis =
    key === "efg_pct"
      ? num + " weighted makes · " + volume
      : key === "fta_rate"
        ? num + " FTA · " + volume
        : num + " of " + den + (den === "1" ? " attempt" : " attempts");
  return { basis, volume };
}

/** Use the engine's ranking column and observed inputs, including bounds.
 * Never reverse engineer makes or attempts from a displayed percentage. */
export function shootingRank(data: SearchResult) {
  const plan = ranked(data);
  const key = plan?.key;
  if (!plan || !isShooting(key)) return;
  const fields = key === "ts_pct" ? ["fga", "fta"] : [attemptField(key)!];
  const floors =
    plan.minimums?.filter((m) => fields.includes(m.stat) && m.minimum > 0) ??
    [];
  const simple = "attempts" in plan && plan.attempts;
  const minimum = simple
    ? "Min. " + amount(simple) + " attempts"
    : floors
        .map(
          (m) =>
            "Minimum " +
            amount(m.minimum) +
            " " +
            floorLabels[m.stat] +
            (m.by.length
              ? " per " + m.by.join(" per ").replaceAll("_", " ")
              : ""),
        )
        .join(" · ");
  const absence =
    !minimum && !volumeFilter(fields, plan.steps, plan.having)
      ? "No minimum attempts for " + catalog[key].label
      : "";
  return {
    key,
    minimum,
    absence,
    inputs: (row: Row) => shootingInputs(row, key),
  };
}
