import type { GameResult } from "../../api/search";
import { amount } from "../../lib/resultDisplay";
import { name, cardValue, type Column } from "./boardColumns";
import { competition } from "./split";

// Keep the full scope for anything this sentence cannot express, including
// differently ordered windows, qualifying floors, and entire-league samples.
export function lineStory(result: GameResult, columns: Column[]) {
  const { request: q, rows } = result;
  const row = rows[0];
  const team = q.subject === "team";
  const id = team ? q.team_ids : q.player_ids;
  if (
    !row ||
    rows.length !== 1 ||
    id?.length !== 1 ||
    id[0] !== (team ? row.team_id : row.player_id) ||
    q.rank ||
    q.minimum > 1 ||
    q.min_attempts ||
    q.start_date ||
    q.end_date ||
    q.end_season ||
    q.period ||
    q.court_minutes ||
    q.sequence ||
    q.matchup ||
    q.split_by_player ||
    q.game_ids?.length ||
    (!team && q.team_ids?.length) ||
    q.opponent_ids?.length ||
    q.analysis?.having.length ||
    q.analysis?.minimums.length ||
    q.analysis?.within.length ||
    q.analysis?.top ||
    (q.basis && q.basis !== "game") ||
    columns.length > 4 ||
    columns.some((c) => c.get(row) == null)
  )
    return;
  const parts: string[] = [];
  let resultFilter = "",
    venue = "",
    division = "";
  for (const s of q.steps) {
    if (
      "field" in s &&
      s.field === "division" &&
      s.side === "opponent" &&
      !division
    )
      division = s.value;
    else if ("venue" in s && !venue)
      venue =
        s.venue === "away"
          ? "road"
          : s.venue === "home"
            ? "home"
            : "neutral-site";
    else if ("wl" in s && !resultFilter)
      resultFilter = s.wl === "W" ? "win" : "loss";
    else return;
  }
  if (venue) parts.push(venue);
  if (resultFilter) parts.push(resultFilter === "win" ? "wins" : "losses");
  if (division) parts.push(division + " Division");
  const count = row.sample.performances;
  const games = [
    amount(count),
    venue,
    count === 1
      ? resultFilter || "game"
      : resultFilter === "loss"
        ? "losses"
        : resultFilter === "win"
          ? "wins"
          : "games",
  ]
    .filter(Boolean)
    .join(" ");
  const when =
    (division ? " against the " + division + " Division" : "") +
    " during the " +
    competition(q) +
    ".";
  const numbers = columns.map((c) => cardValue(row, c));
  const values = new Intl.ListFormat("en").format(
    columns.map((c, i) => numbers[i] + " " + c.title),
  );
  const who = name(row);
  if (
    q.calculation === "record" &&
    !q.analysis &&
    typeof row.value === "number"
  )
    return {
      condition: parts.join(" · "),
      lead: who + " went ",
      value: numbers[0],
      end: " (" + (100 * row.value).toFixed(1) + "%) in " + games + when,
    };
  const method = q.analysis
    ? columns.every((c) => c.key.startsWith("avg_"))
      ? "average"
      : "mixed"
    : q.calculation;
  const verb =
    method === "average"
      ? "averaged"
      : method === "total"
        ? "totaled"
        : ["mixed", "rate"].includes(method)
          ? "posted"
          : undefined;
  if (!verb) return;
  return {
    condition: parts.join(" · "),
    lead: who + " " + verb + " ",
    value: values,
    end: " in " + games + when,
  };
}
