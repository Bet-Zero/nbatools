import { perSubject } from "../lib/search";
import type { Game, GameResult, ResultRow } from "./search";
import catalog from "./statLines.json";

// A drill for one named subject includes the entire box line, participation
// evidence and rolling windows. Only those records can survive a measure edit.
// The new summary, eligibility and differences always come from the engine.
const recent = new Map<string, { at: number; games: Game[] }>();
const lineMetrics = new Set(Object.values(catalog).map((spec) => spec.metric));
export const clearGameLogs = () => recent.clear();

function scope(result: GameResult, row: ResultRow) {
  const { generation, cutoff } = result;
  const { metric, calculation, analysis, ...q } = result.request;
  const subject = q.subject;
  const team = subject === "team";
  const id = team ? row.team_id : row.player_id;
  if (
    !generation ||
    !cutoff ||
    result.complete !== true ||
    result.context_only ||
    result.membership_complete === false ||
    result.drill != null ||
    (row.evidence &&
      (!row.evidence.sample_complete || !row.evidence.membership_complete)) ||
    !id ||
    !(team ? q.team_ids : q.player_ids)?.includes(id) ||
    !subject ||
    !perSubject(result.request) ||
    q.sequence ||
    q.period ||
    q.matchup ||
    q.end_season ||
    (q.basis && q.basis !== "game") ||
    q.minimum !== 1 ||
    q.min_attempts ||
    q.rank ||
    q.limit ||
    !["average", "total", "rate", "record"].includes(calculation) ||
    (analysis &&
      (analysis.top ||
        analysis.rank_by ||
        analysis.minimums.length ||
        analysis.having.length ||
        analysis.within.length)) ||
    !row.game_ids.length ||
    row.game_ids.length > 100 ||
    row.game_ids.length !== row.sample.performances
  )
    return;
  const metrics = analysis
    ? analysis.measures.map((k) => catalog[k].metric)
    : [metric];
  if (metrics.some((k) => !lineMetrics.has(k))) return;
  // Keep all predicates, in order. Matching IDs alone are insufficient
  // because the same game can explain two different participation rules.
  const key = JSON.stringify([
    generation,
    cutoff,
    q,
    id,
    // Explicit playing time can use a more precise clock on open seasons.
    metrics.includes("minutes"),
    row.group,
    row.game_ids,
  ]);
  return { key, metrics, team, id };
}

function compatible(
  result: GameResult,
  row: ResultRow,
  games: Game[],
  selected: NonNullable<ReturnType<typeof scope>>,
) {
  const { metrics, team, id } = selected;
  return (
    games.length === row.game_ids.length &&
    games.every(
      (g, i) =>
        g.game_id === row.game_ids[i] &&
        (team ? g.team_id : g.player_id) === id &&
        g.stats?.season === result.request.season &&
        metrics.every((k) => k === "win_pct" || Object.hasOwn(g.stats!, k)),
    )
  );
}

export function canPairLogs(first: GameResult, other: GameResult) {
  if (
    first.rows.length !== 1 ||
    other.rows.length !== 1 ||
    first.generation !== other.generation ||
    first.cutoff !== other.cutoff
  )
    return false;
  const a = first.rows[0],
    b = other.rows[0];
  const count = a.game_ids.length + b.game_ids.length;
  return (
    count <= 50 &&
    new Set([...a.game_ids, ...b.game_ids]).size === count &&
    !!scope(first, a) &&
    !!scope(other, b)
  );
}

export function matchingLog(result: GameResult, row: ResultRow) {
  const selected = scope(result, row);
  if (!selected) return;
  const hit = recent.get(selected.key);
  if (!hit) return;
  if (Date.now() - hit.at >= 5 * 60_000) {
    recent.delete(selected.key);
    return;
  }
  if (compatible(result, row, hit.games, selected))
    return structuredClone(hit.games);
}

export function rememberLog(result: GameResult, row: ResultRow, games: Game[]) {
  const selected = scope(result, row);
  if (!selected || !compatible(result, row, games, selected)) return;
  recent.delete(selected.key);
  recent.set(selected.key, { at: Date.now(), games: structuredClone(games) });
  if (recent.size > 6) recent.delete(recent.keys().next().value!);
}
