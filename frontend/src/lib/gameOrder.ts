import { metricLabels, type Metric } from "../api/search";
import { groups } from "./search";
import type { Game, GameResult, ResultRow } from "../api/search";
import catalog from "../api/statLines.json";
// Row-level display only. Explicit null, incomplete inputs and no
// attempts remain different from a verified miss. Never write the result
// back to a game or use a subset of the log as an aggregate.
export function shotMetric(metric: string) {
  return [
    "fg_pct",
    "fg3_pct",
    "ft_pct",
    "ts_pct",
    "efg_pct",
    "fta_rate",
  ].includes(metric);
}
export function shotCredit(metric: string, read: (key: string) => unknown) {
  if (!shotMetric(metric)) return;
  const spec = catalog[metric as keyof typeof catalog];
  const inputs = spec.inputs.map(read);
  if (
    !inputs.every(
      (n): n is number =>
        typeof n === "number" && Number.isSafeInteger(n) && n >= 0,
    )
  )
    return;
  const [a, b, c] = inputs;
  if (metric === "efg_pct" && (b > a || a > c)) return;
  const made = metric === "efg_pct" ? a + 0.5 * b : a;
  const attempts =
    metric === "ts_pct" ? 2 * (b + 0.44 * c) : metric === "efg_pct" ? c : b;
  if (metric !== "fta_rate" && !attempts && made) return;
  if (
    "maximum_fraction" in spec &&
    spec.maximum_fraction === 1 &&
    made > attempts
  )
    return;
  // The published TS volume includes a decimal weight. The engine
  // divides with integer weights so even the last bit agrees across logs,
  // pooled samples and the exact ratio used for comparisons.
  const numerator = metric === "ts_pct" ? 25 * a : made;
  const denominator = metric === "ts_pct" ? 50 * b + 22 * c : attempts;
  if (
    !Number.isSafeInteger(denominator) ||
    (metric === "ts_pct" && !Number.isSafeInteger(numerator))
  )
    return;
  return {
    raw: denominator ? numerator / denominator : null,
    inputs: [made, attempts] as const,
  };
}

export function gameValue(g: Game, k: string) {
  if (k === "pts" || k === "ast" || k === "reb") return g[k];
  const stats = g.stats;
  if (!stats || k in stats || k + "_min" in stats || k + "_max" in stats)
    return stats?.[k];
  return shotCredit(k, (key) =>
    key + "_min" in stats || key + "_max" in stats
      ? undefined
      : key === "pts"
        ? g.pts
        : stats[key],
  )?.raw;
}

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

// Games, wins and losses describe the sample, not points scored in a box.
export function lineFields(result: GameResult) {
  const line = result.request.analysis;
  return line
    ? [line.rank_by, ...line.measures].flatMap((k) =>
        k && k !== "games" && catalog[k].metric !== "win_pct"
          ? [catalog[k].metric]
          : [],
      )
    : [];
}
export function logMetric(result: GameResult) {
  const q = result.request;
  const first = lineFields(result)[0];
  if (first && Object.hasOwn(metricLabels, first)) return first as Metric;
  const condition = q.steps.find(
    (s) => "stat" in s && (!s.owner || s.owner === "subject"),
  );
  if (
    condition &&
    "stat" in condition &&
    (q.calculation === "count" ||
      (["record", "wins", "losses"].includes(q.calculation) &&
        Object.values(catalog).some((spec) => spec.metric === condition.stat)))
  )
    return condition.stat;
  const key = q.metric;
  return q.calculation === "record" || key === "win_pct" ? "pts" : key;
}
export function outcomeStreak({ request: q }: GameResult) {
  return (
    !!q.sequence &&
    q.sequence !== "rolling" &&
    q.calculation === "count" &&
    !q.analysis &&
    q.steps.some((s) => "wl" in s) &&
    q.steps.every((s) => "wl" in s || "venue" in s)
  );
}
export function supportingMetric(result: GameResult) {
  if (pairedBox(result)) return "pts";
  const q = result.request;
  return !q.court_minutes &&
    (!q.basis || q.basis === "game") &&
    !q.matchup &&
    (q.analysis || q.calculation === "count")
    ? logMetric(result)
    : q.metric;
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
    games.some(
      (game) => key in (game.stats ?? {}) || gameValue(game, key) != null,
    ),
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
          ...lineFields(result).filter(
            (key) =>
              key !== "win_pct" &&
              games.some(
                (game) =>
                  key in (game.stats ?? {}) || gameValue(game, key) != null,
              ),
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
