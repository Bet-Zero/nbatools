import { periodCaption } from "../api/metricTerms";
import type { GameRequest, ResultRow } from "../api/search";
import { metricLabels, type Metric } from "../api/search";
import type { Basis } from "./quantities";
import { advanced, ratings, winContext } from "./search";

const compact = {
  usg_pct: "USG%",
  ast_pct: "AST%",
  reb_pct: "REB%",
  tov_pct: "TOV%",
  off_rating: "OffRtg",
  def_rating: "DefRtg",
  net_rating: "NetRtg",
  pace: "Pace",
  experience_years: "Experience",
  game_score: "Game Score",
  overtimes: "OT periods",
  conference_rank: "Conf. rank",
  division_rank: "Div. rank",
  series_game: "Series game",
  pregame_pct: "Pregame win %",
  standing_pct: "Standings win %",
} satisfies Partial<Record<Metric, string>>;

// A box score is not limited to counting stats and shooting. Point each
// presentation at the same verified game credit, never a substitute stat.
// Advanced percentages come in points (33), standings in fractions (.33).
export function gameContext(k: string) {
  if (!Object.hasOwn(compact, k)) return;
  const key = k as keyof typeof compact;
  const log = compact[key];
  const title = metricLabels[key];
  const percentage = advanced.has(key);
  const standing = winContext.has(key);
  const rating = ratings.has(key);
  const rank = key === "conference_rank" || key === "division_rank";
  const average =
    key === "pregame_pct"
      ? "Team win % before tipoff"
      : rating || standing
        ? title
        : key === "usg_pct"
          ? "Est. USG%"
          : percentage
            ? log
            : key === "overtimes"
              ? "OT periods/G"
              : key === "game_score"
                ? "Avg Game Score"
                : key === "experience_years"
                  ? "Avg experience (years)"
                  : "Avg " + title.toLowerCase();
  return {
    key,
    log,
    title,
    average,
    percentage,
    standing,
    rating,
    rank,
    additive: key === "overtimes" || key === "game_score",
  };
}

export function contextLabel(k: string, b: Basis, period?: string | null) {
  const field = gameContext(k);
  if (!field) return;
  if (b === "total") return "Total " + field.log;
  if (b === "average" && field.key === "game_score" && period)
    return "Game Score / " + periodCaption(period);
  if (
    b === "average" ||
    ((b === "value" || b === "ratio") && field.rating) ||
    (b === "fraction" && field.standing) ||
    (b === "percent" && field.percentage)
  )
    return field.average;
}

// These are game-weighted means of team records. The game API
// intentionally has no made/attempted pair for them.
export function teamMean(q: GameRequest, row: ResultRow) {
  const s = row.sample,
    n = s.team_games;
  return (
    winContext.has(q.metric) &&
    !q.analysis &&
    q.calculation === "average" &&
    (!q.basis || q.basis === "game") &&
    !q.split_by_player &&
    !q.split_difference &&
    s.numerator == null &&
    s.denominator == null &&
    typeof n === "number" &&
    Number.isSafeInteger(n) &&
    n > 0 &&
    n === s.performances &&
    n === s.games &&
    typeof s.average === "number" &&
    s.average >= 0 &&
    s.average <= 1 &&
    (row.answer_value === undefined || s.average === row.answer_value) &&
    s.average === row.value
  );
}

export function contextPhrase(k: string, b: Basis, team: boolean) {
  const field = gameContext(k);
  if (!field || !contextLabel(k, b)) return;
  const owner = team ? "" : "team ";
  if (field.standing)
    return (
      "average " +
      owner +
      (k === "pregame_pct" ? "pregame" : "standings") +
      " win percentage"
    );
  if (field.rank) return "average " + owner + field.title.toLowerCase();
  if (field.rating) return field.title.toLowerCase();
  if (field.percentage)
    return k === "usg_pct"
      ? "estimated usage rate"
      : field.title.toLowerCase().replace(" %", " percentage");
  if (k === "overtimes")
    return b === "total"
      ? "number of overtime periods"
      : "average number of overtime periods";
  if (k === "game_score")
    return b === "total" ? "total Game Score" : "average Game Score";
  if (k === "experience_years") return "average NBA experience";
  if (k === "series_game") return "average series game number";
}
