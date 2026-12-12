import {
  dimensions,
  metricLabels,
  type GameRequest,
  type GameResult,
  type Metric,
  type Step,
} from "../api/search";

export const calculationLabels = {
  average: "Per game",
  total: "Total",
  count: "Count",
  games: "Game log",
  high: "High",
  low: "Low",
  rate: "Rate",
  record: "Win–loss record",
  wins: "Wins",
  losses: "Losses",
  distinct_games: "Distinct NBA games",
  team_games: "Team games",
  distinct_players: "Distinct players",
};
export const groupLabels = {
  ...dimensions,
  player_venue: "Player and venue",
  all: "All matches",
};

export const advanced = new Set<Metric>([
  "usg_pct",
  "ast_pct",
  "reb_pct",
  "tov_pct",
]);
export const canSetAttempts = new Set<Metric>([
  "fg_pct",
  "fg3_pct",
  "ft_pct",
  "efg_pct",
]);
export const rates = new Set<Metric>([
  ...canSetAttempts,
  ...advanced,
  "ts_pct",
  "win_pct",
]);
export const playerOnly = new Set<Metric>([
  "plus_minus",
  "game_score",
  "double_double",
  "triple_double",
  ...advanced,
]);
export const independent = new Set<GameRequest["calculation"]>([
  "games",
  "count",
  "wins",
  "losses",
  "record",
  "distinct_games",
  "team_games",
  "distinct_players",
]);
export const negative = new Set<Metric>(["game_score", "margin", "plus_minus"]);

export function groups(request: GameRequest) {
  const by = request.group_by;
  return Array.isArray(by)
    ? by
    : by === "all"
      ? []
      : by === "player_venue"
        ? (["player", "venue"] as const)
        : [by];
}

type Names = GameResult["identities"];
function namesFor(ids: number[], kind: "players" | "teams", names?: Names) {
  return ids
    .map(
      (id) => names?.[kind]?.find((item) => item.id === id)?.name || "#" + id,
    )
    .join(", ");
}

export function describeStep(step: Step, names?: Names): string {
  if ("wl" in step) return step.wl === "W" ? "Wins" : "Losses";
  if ("last" in step)
    return "Last " + step.last + (step.last === 1 ? " game" : " games");
  if ("venue" in step) return step.venue;
  if ("op" in step)
    return (
      (step.op === "not" ? "Exclude " : "") +
      "(" +
      step.conditions
        .map((child) => describeStep(child, names))
        .join(step.op === "or" ? " OR " : " AND ") +
      ")"
    );
  if ("ids" in step)
    return (
      (step.side === "team" ? "Team " : "Opponent ") +
      namesFor(step.ids, "teams", names)
    );
  if ("player_id" in step)
    return [
      step.side === "opponent" ? "Opponent" : "Team",
      step.state ?? "with",
      namesFor([step.player_id], "players", names),
      step.conditions?.map((child) => describeStep(child, names)).join(" AND "),
    ]
      .filter(Boolean)
      .join(" ");
  const { min_value: low, max_value: high } = step;
  const bounds =
    low == null
      ? (step.strict_max ? "< " : "≤ ") + high
      : high == null
        ? (step.strict_min ? "> " : "≥ ") + low
        : high === low && !step.strict_min && !step.strict_max
          ? "= " + low
          : (step.strict_min ? "(" : "[") +
            low +
            ", " +
            high +
            (step.strict_max ? ")" : "]");
  const owner =
    step.owner === "team"
      ? "Team "
      : step.owner === "opponent"
        ? "Opponent "
        : "";
  return owner + metricLabels[step.stat] + " " + bounds;
}

export function describeScope(request: GameRequest, names?: Names): string {
  const team = request.subject === "team";
  const by = groups(request);
  return [
    [request.season, request.end_season].filter(Boolean).join(" through ") +
      " " +
      request.season_type.toLowerCase(),
    request.start_date && "From " + request.start_date,
    request.end_date && "Through " + request.end_date,
    request.player_ids?.length
      ? namesFor(request.player_ids, "players", names)
      : !team && !request.team_ids
        ? "All players"
        : "",
    request.team_ids?.length
      ? namesFor(request.team_ids, "teams", names)
      : team && "All teams",
    request.opponent_ids?.length &&
      "vs " + namesFor(request.opponent_ids, "teams", names),
    request.game_ids?.length && "Games " + request.game_ids.join(", "),
    request.steps.map((step) => describeStep(step, names)).join(" → "),
    request.minimum > 1
      ? "Min. " + request.minimum + " games per " + (team ? "team" : "player")
      : "",
    request.min_attempts && "Min. " + request.min_attempts + " attempts",
    request.group_by !== (request.subject ?? "player")
      ? by.length
        ? "By " + by.map((dim) => dimensions[dim].toLowerCase()).join(" and ")
        : "All matches"
      : "",
    request.rank
      ? request.rank === "asc"
        ? "Lowest first"
        : "Highest first"
      : "",
    request.limit ? "Display limit " + request.limit : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function describeRequest(request: GameRequest) {
  return [
    metricLabels[request.metric],
    calculationLabels[request.calculation],
    describeScope(request),
  ].join(" · ");
}

export function seasonName(year: number) {
  return String(year) + "-" + String(year + 1).slice(-2);
}

export function currentSeasonYear(nowAt = new Date()) {
  const now = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Detroit",
    year: "numeric",
    month: "numeric",
  }).formatToParts(nowAt);
  const part = (key: string) =>
    Number(now.find((item) => item.type === key)?.value);
  return part("year") - (part("month") < 8 ? 1 : 0);
}

export function newRequest(): GameRequest {
  return {
    season: seasonName(currentSeasonYear()),
    season_type: "Regular Season",
    steps: [],
    metric: "pts",
    calculation: "average",
    minimum: 1,
    group_by: "player",
    rank: "desc",
  };
}
