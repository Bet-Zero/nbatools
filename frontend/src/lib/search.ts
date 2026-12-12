import { metricLabels, type GameRequest, type Step } from "../api/search";

export const calculationLabels = {
  average: "Per game",
  total: "Total",
  count: "Game count",
  games: "Game log",
};

export const groupLabels = {
  player: "Player",
  player_venue: "Player and venue",
};

export function describeStep(step: Step): string {
  if ("wl" in step) return step.wl === "W" ? "Wins" : "Losses";
  if ("last" in step)
    return "Last " + step.last + (step.last === 1 ? " game" : " games");
  const { min_value: low, max_value: high } = step;
  const bounds =
    low == null
      ? "≤ " + high
      : high == null
        ? "≥ " + low
        : high === low
          ? "= " + low
          : low + "–" + high;
  return metricLabels[step.stat] + " " + bounds;
}

export function describeScope(request: GameRequest): string {
  return [
    request.season + " " + request.season_type.toLowerCase(),
    request.player_ids?.length
      ? "Player IDs " + request.player_ids.join(", ")
      : "All players",
    request.steps.map(describeStep).join(" → "),
    request.minimum > 1 ? "Min. " + request.minimum + " games per player" : "",
    request.group_by === "player_venue" ? "Split by venue" : "",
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
