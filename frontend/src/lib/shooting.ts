import type { ResultRow, Step } from "../api/search";
import type { SearchResult, StudyRow, Test } from "../api/study";
import catalog from "../api/statLines.json";
import { amount } from "./resultDisplay";
import { attemptField, floorLabels } from "./statLines";

const labels = { fga: "FGA", fg3a: "3PA", fta: "FTA" };
type Row = ResultRow | StudyRow;
type Shot = "fg_pct" | "fg3_pct" | "ft_pct" | "efg_pct" | "ts_pct" | "fta_rate";

export function efficiency(key: string): key is "ts_pct" | "efg_pct" {
  return key === "ts_pct" || key === "efg_pct";
}

export function efficiencyLabel(key: "ts_pct" | "efg_pct") {
  return key === "ts_pct"
    ? "a true shooting percentage"
    : "an effective field goal percentage";
}

function isShooting(key: string | undefined): key is Shot {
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
  return !!(
    steps?.some((s) =>
      "op" in s
        ? volumeFilter(fields, s.conditions)
        : "stat" in s &&
          (!s.owner || s.owner === "subject") &&
          fields.includes(s.stat) &&
          (s.min_value != null || s.max_value != null),
    ) ||
    having?.some((h) => fields.includes(h.column.replace(/^(total|avg)_/, "")))
  );
}

export function shootingInputs(row: Row, key: Shot) {
  const simple = "sample" in row && !row.rate_inputs;
  const pair = simple
    ? [row.sample.numerator, row.sample.denominator]
    : row.rate_inputs?.[key];
  const evidence = row.evidence;
  const uncertain = evidence?.uncertain_measures.includes(key);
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
