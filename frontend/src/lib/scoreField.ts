import { periodDenominator, periodCaption } from "../api/metricTerms";
import type { GameStage, PeriodScope, StudyResult } from "../api/study";
import type { Basis } from "./quantities";

// These are team credits even in a player's sample. Rest runs between
// team games in this competition, not between the player's appearances.
const fields = {
  team_pts: "Team PTS",
  opp_pts: "Opp PTS",
  margin: "Margin",
  abs_margin: "Gap",
  final_margin: "Final margin",
  final_abs_margin: "Final gap",
  final_team_pts: "Full-game team PTS",
  final_opp_pts: "Full-game opp PTS",
  combined_pts: "Combined PTS",
  rest: "Rest (days)",
  rest_advantage: "Rest edge (days)",
} as const;
export function teamField(key: string) {
  return Object.hasOwn(fields, key)
    ? fields[key as keyof typeof fields]
    : undefined;
}

// A period may qualify the appearance without contributing the value.
// In a player sample game_pts belongs to the player, never to the club.
export function scoreField(key: string) {
  return key === "game_pts" ? "Full-game PTS" : teamField(key);
}
export function fullScore(key: string) {
  return key === "game_pts" || (key.startsWith("final_") && !!teamField(key));
}
export function restField(key: string) {
  return key === "rest" || key === "rest_advantage";
}

// In a player sample, the name above a score can be mistaken for its
// owner. Supply the same attribution even when the sentence is hidden.
export function scoreOwner(metric: string, team: boolean) {
  if (metric === "combined_pts") return "Both teams combined";
  if (team || !teamField(metric)) return;
  if (restField(metric)) return "Team schedule";
  if (metric.endsWith("opp_pts")) return "Team points allowed";
  if (metric.endsWith("team_pts")) return "Team scoring";
  return metric.endsWith("abs_margin")
    ? "Team score gap"
    : "Team scoring margin";
}

export function scoreFieldLabel(
  metric: string,
  basis: Basis,
  period?: PeriodScope | null,
) {
  const label = scoreField(metric);
  if (!label) return;
  if (restField(metric)) {
    if (basis !== "average" && basis !== "total") return;
    return (basis === "total" ? "Total " : "Avg ") + label.toLowerCase();
  }
  if (basis === "total") return "Total " + label;
  if (basis === "average" && fullScore(metric))
    return metric.endsWith("_pts") ? label.replace("PTS", "PPG") : label + "/G";
  if (basis === "average")
    return label + (period ? " / " + periodCaption(period) : "/G");
}

// These are declared games-stage inputs outside the stat-line catalog.
// An identically named computation cannot establish a credit or its basis.
export function declaredScoreField(s: GameStage, key: string) {
  if (!s.measures.includes(key) || (s.basis && s.basis !== "game") || s.shots)
    return;
  const metric = key.replace(/^(avg|total)_/, "");
  if (
    !scoreField(metric) ||
    (fullScore(metric) && !s.period) ||
    ["abs_margin", "final_abs_margin", "combined_pts"].includes(metric)
  )
    return;
  const average = key === "avg_" + metric;
  if (!average && key !== "total_" + metric) return;
  const rest = restField(metric);
  // Period qualification can select a different set of appearances.
  // Team rest still covers the days before the full game.
  const unit = rest ? "days" : "PTS";
  const part = rest || fullScore(metric) ? "G" : periodDenominator(s.period);
  const basis = average ? ("average" as const) : ("total" as const);
  return {
    metric,
    basis,
    label: scoreFieldLabel(metric, basis, s.period)!,
    unit: average ? unit + "/" + part : unit,
    denominator: average ? "games" : null,
  };
}
export function studyScoreField(
  s: GameStage,
  key: string,
  col: StudyResult["columns"][string],
) {
  const field = declaredScoreField(s, key);
  if (
    field &&
    col.unit === field.unit &&
    (col.denominator ?? null) === field.denominator
  )
    return field;
}
