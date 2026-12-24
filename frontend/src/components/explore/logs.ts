import catalog from "../../api/statLines.json";
import { gameStat } from "../../lib/resultDisplay";
import { ApiRequestError } from "../../api/requestError";
import { runSearch } from "../../api/client";
import type { Game, GameResult, ResultRow } from "../../api/search";
export type SampleRow = {
  row: ResultRow;
  result: GameResult;
  drill: number;
  label: string;
  // A display name may change as another identically named row arrives.
  key?: string;
};
export async function loadGames(
  { row, result, drill }: SampleRow,
  signal: AbortSignal,
  saved: Game[] = [],
  onProgress?: (verified: Game[]) => void,
) {
  // Only expose the final, complete sample to tables, charts and exports.
  const games = saved.slice();
  const seen = new Set(games.map((g) => g.game_id));
  const { generation, request } = result;
  for (;;) {
    signal.throwIfAborted();
    const page = await runSearch(
      { request, generation, drill, offset: games.length, page_size: 50 },
      signal,
    );
    if ("view" in page || !Array.isArray(page.rows[0]?.value))
      throw Error("Game details unavailable.");
    const match = page.rows[0];
    if (
      page.generation !== generation ||
      page.drill !== drill ||
      page.offset !== games.length ||
      page.cutoff !== result.cutoff ||
      match.player_id !== row.player_id ||
      match.team_id !== row.team_id ||
      match.sample.performances !== row.sample.performances ||
      JSON.stringify(page.request) !== JSON.stringify(request)
    )
      throw new ApiRequestError(
        "The selected sample changed. Run the question again.",
        "generation_changed",
      );
    const batch = page.rows[0].value;
    const count = games.length + batch.length;
    if (
      count > row.sample.performances ||
      !batch.length ||
      page.has_more !== count < row.sample.performances
    )
      throw Error("Incomplete game log.");
    signal.throwIfAborted();
    for (const game of batch) {
      if (seen.has(game.game_id)) throw Error("Duplicate game in this sample.");
      seen.add(game.game_id);
      games.push(game);
    }
    if (!page.has_more) break;
    onProgress?.(games.slice());
  }
  if (row.game_ids.some((id) => !seen.has(id)))
    throw Error("The full sample could not be verified.");
  return games;
}
export const gameValue = (g: Game, k: string) =>
  k === "pts" || k === "ast" || k === "reb" ? g[k] : g.stats?.[k];

export type LogView = { sort: string; asc: boolean; venue: string };
export const defaultLog: LogView = { sort: "Date", asc: false, venue: "" };
/** A presentation sort always keeps nulls last. Date breaks equal display
 * values, while the original order remains available for chronological series. */
export function orderedGames(games: Game[], { sort, asc, venue }: LogView) {
  const value = (g: Game) =>
    sort === "Date"
      ? g.game_date
      : sort === "Opp"
        ? g.opponent_team_abbr
        : sort === "Result"
          ? g.stats?.margin
          : gameValue(g, sort);
  return games
    .filter((g) => !venue || g.venue === venue)
    .sort((a, b) => {
      const x = value(a),
        y = value(b);
      return (
        (x == null || y == null
          ? Number(x == null) - Number(y == null)
          : (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1)) ||
        b.game_date.localeCompare(a.game_date) ||
        b.game_id.localeCompare(a.game_id)
      );
    });
}

export function logMetric(result: GameResult) {
  const q = result.request;
  const spec = q.analysis?.rank_by && catalog[q.analysis.rank_by];
  const key = spec ? spec.metric : q.metric;
  return q.calculation === "record" || key === "win_pct" ? "pts" : key;
}
export function gameFields(
  result: GameResult,
  first = logMetric(result),
  columns?: string[],
  sort?: string,
) {
  const requested =
    result.request.analysis?.measures
      .map((k) => catalog[k].metric)
      .filter((k) => k !== "win_pct") ?? [];
  const promoted = [...new Set([first, ...requested])];
  const compact = [...new Set([...promoted, "pts", "reb", "ast"])].slice(
    0,
    Math.max(3, promoted.length),
  );
  // Keep an active sort visible through a display change. Do not turn a
  // record or a sample count into an invented game-level statistic.
  const fields = columns ? [...new Set([...promoted, ...columns])] : compact;
  if (
    sort &&
    !["Date", "Result", "Opp"].includes(sort) &&
    !fields.includes(sort)
  )
    fields.push(sort);
  return fields.filter((k) => k !== "win_pct" && k !== "games");
}
export const gameLabel = (k: string) =>
  (
    ({
      minutes: "MIN",
      plus_minus: "±",
      fg_pct: "FG%",
      fg3_pct: "3P%",
      ft_pct: "FT%",
      fta_rate: "FTA/FGA",
      efg_pct: "eFG%",
      ts_pct: "TS%",
      fg3m: "3PM",
      fg3a: "3PA",
    }) as Record<string, string>
  )[k] || k.toUpperCase();
export function gameCell(g: Game, k: string) {
  const v = gameValue(g, k);
  return typeof v === "number" && k === "minutes"
    ? v.toFixed(1)
    : gameStat(k, v, g.stats);
}
