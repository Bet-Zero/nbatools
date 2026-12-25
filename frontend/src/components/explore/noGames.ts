import type { GameResult, GameRequest } from "../../api/search";
import { validRequest } from "../../lib/answerLink";
import { seasonSpan } from "../../lib/search";

const counts: Record<string, string> = {
  pts: "points",
  ast: "assists",
  reb: "rebounds",
  stl: "steals",
  blk: "blocks",
  fg3m: "made threes",
  tov: "turnovers",
  minutes: "minutes",
};

/** A confirmed empty sample is not a zero average. Say which condition
 * failed only when there is one subject and the filters can be read literally.
 * The number checked before filtering and a season high are not in this result. */
export function noGames(r: GameResult) {
  const q = r.request;
  if (
    r.complete !== true ||
    r.display_complete === false ||
    r.context_only ||
    r.excluded ||
    r.group_count ||
    r.matched.performances ||
    r.rows.length ||
    r.drill != null ||
    q.analysis ||
    q.matchup ||
    q.sequence ||
    q.period ||
    q.split_by_player ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    q.start_date ||
    q.end_date ||
    q.minimum > 1 ||
    q.min_attempts ||
    q.game_ids?.length ||
    q.rank ||
    (q.end_season && q.end_season !== q.season) ||
    ![
      "average",
      "total",
      "games",
      "count",
      "rate",
      "record",
      "high",
      "low",
    ].includes(q.calculation)
  )
    return;
  const team = q.subject === "team";
  const ids = team ? q.team_ids : q.player_ids;
  const who = (team ? r.identities?.teams : r.identities?.players)?.find(
    (p) => p.id === ids?.[0],
  )?.name;
  if (
    !who ||
    ids?.length !== 1 ||
    (team ? q.player_ids : q.team_ids)?.length ||
    q.group_by !== (team ? "team" : "player") ||
    (q.opponent_ids?.length ?? 0) > 1
  )
    return;
  const opponent = r.identities?.teams.find(
    (t) => t.id === q.opponent_ids?.[0],
  )?.name;
  if (q.opponent_ids?.length && !opponent) return;
  const scope = seasonSpan(q) + " " + q.season_type.toLowerCase();
  let floor, outcome, location, presence;
  for (const step of q.steps) {
    if (
      "stat" in step &&
      !floor &&
      (!step.owner || step.owner === "subject") &&
      counts[step.stat] &&
      step.min_value != null &&
      step.min_value > 0 &&
      !step.strict_min &&
      step.max_value == null
    )
      floor = step.min_value + "+ " + counts[step.stat];
    else if ("wl" in step && !outcome)
      outcome = step.wl === "W" ? "wins" : "losses";
    else if ("venue" in step && !location)
      location =
        step.venue === "home"
          ? "home "
          : step.venue === "away"
            ? "road "
            : "neutral-site ";
    else if (
      "player_id" in step &&
      !presence &&
      step.side !== "opponent" &&
      !step.reason &&
      !step.conditions?.length &&
      step.state !== "missed"
    ) {
      const name = r.identities?.players.find(
        (p) => p.id === step.player_id,
      )?.name;
      if (!name) return;
      presence = (step.state ?? "with") + " " + name;
    } else return;
  }
  const context = [who, opponent && "vs " + opponent, presence]
    .filter(Boolean)
    .join(" · ");
  const games = (location ?? "") + (outcome ?? "games");
  let next: GameRequest, action: string;
  if (floor) {
    next = { ...q, steps: q.steps.filter((s) => !("stat" in s)) };
    action = "Remove the " + floor + " filter";
  } else if (opponent) {
    next = { ...q, opponent_ids: undefined };
    action = "Remove the opponent filter";
  } else return;
  if (!validRequest(next)) return;
  return {
    title: floor ? "0 " + games + " with " + floor : "No matching " + games,
    context,
    scope,
    next,
    action,
  };
}
