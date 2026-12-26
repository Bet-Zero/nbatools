import type { StudyRequest } from "../api/study";
import catalog from "../api/statLines.json";
import { studyTeam } from "./studyTeams";

// Describe only a distinct player count at the exact granularity where
// the threshold was tested. Keep all other plans in the detailed view.
export function playerCount(q: StudyRequest) {
  const [games, count] = q.stages;
  if (
    q.stages.length !== 2 ||
    games.kind !== "games" ||
    count.kind !== "summary" ||
    count.source !== games.name ||
    count.metrics.length !== 1 ||
    count.metrics[0].op !== "distinct" ||
    count.metrics[0].column !== "player" ||
    count.metrics[0].weight ||
    count.having?.length ||
    count.compute?.length ||
    count.rank ||
    (games.subject ?? "player") !== "player" ||
    (games.basis ?? "game") !== "game" ||
    games.window ||
    games.boundary ||
    games.member ||
    games.period ||
    games.shots ||
    games.bands?.length ||
    games.grid ||
    games.opposed ||
    games.rank ||
    games.compute?.length ||
    games.subtotals?.length ||
    games.minimums?.length ||
    games.player_ids?.length ||
    games.game_ids?.length ||
    games.team_ids?.length ||
    games.start_date ||
    games.end_date ||
    games.measures.length !== 1 ||
    games.having?.length !== 1
  )
    return;
  const test = games.having[0];
  const monthly = count.by.join() === "month";
  if (
    (count.by.length && !monthly) ||
    games.by?.join() !== (monthly ? "player,month" : "player") ||
    test.column !== games.measures[0] ||
    test.op !== "ge" ||
    typeof test.value !== "number" ||
    !Number.isFinite(test.value)
  )
    return;
  const measure = catalog[test.column as keyof typeof catalog];
  if (
    measure?.calculation !== "average" ||
    !measure.label.endsWith(" per game")
  )
    return;
  const teams = (games.opponent_ids ?? []).map((id) => studyTeam(id, games));
  if (teams.some((t) => !t)) return;
  const against = teams.length
    ? " against " +
      new Intl.ListFormat("en", { type: "disjunction" }).format(
        teams as string[],
      )
    : "";
  let venue = "",
    outcome = "";
  for (const step of games.steps ?? []) {
    if ("wl" in step && !outcome) outcome = step.wl === "W" ? "wins" : "losses";
    else if ("venue" in step && !venue)
      venue = step.venue === "away" ? "road" : step.venue;
    else return;
  }
  const where =
    venue || outcome
      ? " in " + [venue, outcome || "games"].filter(Boolean).join(" ")
      : "";
  const threshold =
    test.value + "+ " + measure.label.toLowerCase() + where + against;
  const period =
    [games.season, games.end_season].filter(Boolean).join(" through ") +
    " " +
    games.season_type.toLowerCase();
  return {
    key: count.metrics[0].id,
    monthly,
    threshold,
    title:
      "Players averaging " +
      threshold +
      (monthly ? " by month" : "") +
      " · " +
      period,
  };
}
