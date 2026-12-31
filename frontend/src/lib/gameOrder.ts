import { groups } from "./search";
import type { Game, GameResult, ResultRow } from "../api/search";
import catalog from "../api/statLines.json";
export const gameValue = (g: Game, k: string) =>
  k === "pts" || k === "ast" || k === "reb" ? g[k] : g.stats?.[k];

export type LogView = {
  sort: string;
  asc: boolean;
  venue: string;
  expanded?: boolean;
  offset?: number;
};
export const defaultLog: LogView = { sort: "Date", asc: false, venue: "" };
function sortValue(g: Game, sort: string) {
  if (sort === "Date" || sort === "date") return g.game_date;
  if (sort === "team") return g.team_abbr;
  if (sort === "Opp" || sort === "matchup") return g.opponent_team_abbr;
  const s = g.stats;
  if (sort === "Result" || sort === "wl") {
    if (
      typeof s?.final_team_pts === "number" &&
      typeof s.final_opp_pts === "number"
    )
      return s.final_team_pts - s.final_opp_pts;
    return s?.period ? undefined : s?.margin;
  }
  if (sort === "minutes" && typeof s?.appearance_seconds === "number")
    return s.appearance_seconds / 60;
  return gameValue(g, sort);
}
/** A presentation sort always keeps nulls last. Date breaks equal display
 * values, while the original order remains available for chronological series. */
export function orderedGames(
  games: Game[],
  { sort, asc, venue }: LogView,
  credit?: (g: Game) => number | undefined,
) {
  return games
    .filter((g) => !venue || g.venue === venue)
    .sort((a, b) => {
      const x = credit ? credit(a) : sortValue(a, sort),
        y = credit ? credit(b) : sortValue(b, sort);
      return (
        (x == null || y == null
          ? Number(x == null) - Number(y == null)
          : (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1)) ||
        b.game_date.localeCompare(a.game_date) ||
        b.game_id.localeCompare(a.game_id)
      );
    });
}

// Combined-score rows contain both sides of the same game. Never choose
// one side as the subject or present a result from one team's perspective.
export function combinedClubs(row: ResultRow, result?: GameResult) {
  const q = result?.request;
  const teams = row.team_abbrs;
  if (
    q?.subject === "team" &&
    q.metric === "combined_pts" &&
    groups(q).join() === "game" &&
    row.group?.game &&
    row.sample.games === 1 &&
    row.sample.performances === 2 &&
    row.sample.start_date &&
    row.sample.start_date === row.sample.end_date &&
    teams?.length === 2 &&
    teams[0] !== teams[1]
  )
    return teams.join(" vs ");
}

// The two records of a combined score describe the same game from
// opposite sides. Keep their inherited rank, never the drill offset.
export function pairedBox(r: GameResult) {
  if (r.drill == null || r.rows.length !== 1) return false;
  const row = r.rows[0];
  if (
    !combinedClubs(row, r) ||
    !Array.isArray(row.value) ||
    row.value.length !== 2 ||
    row.game_ids.length !== 2
  )
    return false;
  const [a, b] = row.value;
  return (
    a.team_id !== b.team_id &&
    a.team_id === b.opponent_team_id &&
    b.team_id === a.opponent_team_id &&
    a.wl !== b.wl &&
    a.opponent_team_abbr === b.team_abbr &&
    b.opponent_team_abbr === a.team_abbr &&
    a.team_abbr !== b.team_abbr &&
    a.pts != null &&
    b.pts != null &&
    a.pts !== b.pts &&
    a.pts > b.pts === (a.wl === "W") &&
    a.pts + b.pts === row.answer_value &&
    row.value.every(
      (g, i) =>
        !g.player_id &&
        (g.stats?.pts == null || g.stats.pts === g.pts) &&
        (g.stats?.team_pts == null || g.stats.team_pts === g.pts) &&
        (g.stats?.opp_pts == null ||
          g.stats.opp_pts === (g === a ? b.pts : a.pts)) &&
        g.game_id === row.group?.game &&
        g.game_id === row.game_ids[i] &&
        g.game_date === row.sample.start_date &&
        row.team_abbrs?.includes(g.team_abbr),
    )
  );
}

export function supportingMetric(result: GameResult) {
  return pairedBox(result) ? "pts" : result.request.metric;
}
export function supportingKeys(result: GameResult, games: Game[]) {
  const metric = supportingMetric(result);
  const shotBasis = {
    fg_pct: ["fgm", "fga"],
    fg3_pct: ["fg3m", "fg3a"],
    ft_pct: ["ftm", "fta"],
    efg_pct: ["fgm", "fga", "fg3m"],
    ts_pct: ["pts", "fga", "fta"],
    off_rating: ["pts", "possessions"],
    def_rating: ["opp_pts", "opp_possessions"],
    pace: ["possessions", "opp_possessions", "elapsed"],
    net_rating: ["pts", "opp_pts", "possessions"],
  };
  const inputs = Object.hasOwn(shotBasis, metric)
    ? shotBasis[metric as keyof typeof shotBasis]
    : [];
  const extras = [metric, ...inputs].filter((key) =>
    games.some((game) => key in (game.stats ?? {})),
  );
  const common = result.request.court_minutes
    ? ["minutes", "clock_ranges"]
    : result.request.basis === "on_off"
      ? ["minutes", "plus_minus"]
      : result.request.basis === "clutch"
        ? ["pts", "clutch_events", "fga"]
        : ["pts", "reb", "ast"];
  const keys = result.request.analysis
    ? Array.from(
        new Set([
          ...result.request.analysis.measures
            .map((k) => catalog[k].metric)
            .filter(
              (key) =>
                key !== "win_pct" &&
                games.some((game) => key in (game.stats ?? {})),
            ),
          // The outcome already has its own column.
          ...result.request.analysis.measures
            .flatMap((k) => catalog[k].inputs)
            .filter((key) => key !== "wl"),
          ...result.request.analysis.minimums.flatMap((m) =>
            m.stat === "games" ? [] : [m.stat],
          ),
        ]),
      )
    : Array.from(new Set([...extras, ...common])).slice(0, 3);
  return keys;
}
