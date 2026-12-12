import type { Basis, GameRequest, Metric } from "../../api/search";
import {
  newRequest,
  ratings,
  independent,
  rates,
  percentages,
  playerOnly,
  postseason,
} from "../../lib/search";

const actions = new Set<Metric>([
  "pts",
  "fgm",
  "fga",
  "fg3m",
  "fg3a",
  "ftm",
  "fta",
  "tov",
  "clutch_events",
  "fg_pct",
  "fg3_pct",
  "ft_pct",
  "efg_pct",
  "ts_pct",
]);
const gameGroups = new Set([
  "player",
  "team",
  "month",
  "game",
  "opponent",
  "season",
  "venue",
  "outcome",
  "decade",
  "player_venue",
  "all",
]);

export function groupAllowed(basis: Basis, group: string) {
  if (basis === "lineup") return group === "lineup";
  return basis === "game" ? group !== "lineup" : gameGroups.has(group);
}

export function measureAllowed(basis: Basis, metric: Metric) {
  if (basis === "lineup")
    return metric === "minutes" || ratings.has(metric) || metric === "ts_pct";
  if (basis === "clutch") return actions.has(metric);
  if (basis === "on_off")
    return metric === "minutes" || metric === "plus_minus";
  return metric !== "clutch_events";
}

export function calculationAllowed(
  name: GameRequest["calculation"],
  metric: Metric,
  team: boolean,
  basis: Basis,
) {
  if (basis === "lineup")
    return name === (metric === "minutes" ? "total" : "rate");
  if (basis === "on_off")
    return name === "total" || name === "average" || name === "games";
  if (basis === "clutch" && (postseason.has(name) || name === "appearances"))
    return false;
  if (name === "distinct_players") return !team;
  if (postseason.has(name)) return team;
  if (independent.has(name)) return true;
  if (ratings.has(metric))
    return team && ["rate", "average", "high", "low"].includes(name);
  if (name === "rate") return rates.has(metric);
  if (name === "total") return !percentages.has(metric);
  return true;
}

export function calculationForMeasure(request: GameRequest, metric: Metric) {
  const { calculation, sequence, subject, basis = "game" } = request;
  if (basis === "lineup") return metric === "minutes" ? "total" : "rate";
  if (sequence && sequence !== "rolling") return "count";
  const keep = calculationAllowed(
    calculation,
    metric,
    subject === "team",
    basis,
  );
  if (
    keep &&
    (independent.has(calculation) ||
      calculation === "high" ||
      calculation === "low")
  )
    return calculation;
  if (rates.has(metric) || ratings.has(metric)) return "rate";
  return keep ? calculation : "average";
}

export function startSource(basis: Basis, current: GameRequest): GameRequest {
  const subject =
    basis === "lineup"
      ? "team"
      : basis === "on_off"
        ? "player"
        : (current.subject ?? "player");
  const game = basis === "game";
  const metric =
    basis === "lineup"
      ? "minutes"
      : basis === "on_off"
        ? "plus_minus"
        : measureAllowed(basis, current.metric) &&
            (subject === "player" || !playerOnly.has(current.metric))
          ? current.metric
          : "pts";
  return {
    ...newRequest(),
    season: current.season,
    season_type: current.season_type,
    basis: game ? undefined : basis,
    subject,
    group_by: basis === "lineup" ? "lineup" : subject,
    metric,
    calculation:
      rates.has(metric) || ratings.has(metric)
        ? "rate"
        : game
          ? "average"
          : "total",
    rank: basis === "on_off" ? null : "desc",
  };
}
