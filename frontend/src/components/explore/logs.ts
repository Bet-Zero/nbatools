import { readTiedGames, type TiedTarget } from "./tiedGames";
import catalog from "../../api/statLines.json";
import {
  singleSample,
  streakSample,
  gameSample,
  observedSample,
  sameSample,
  sameGames,
} from "./singleSample";
import { basketballNumber, gameStat } from "../../lib/resultDisplay";
import { ApiRequestError } from "../../api/requestError";
import { runSearch } from "../../api/client";
import {
  checkContinuation,
  collectionPageSize,
} from "../../api/collectionBudget";
import { canPairLogs, matchingLog, rememberLog } from "../../api/logCache";
import { budgetError } from "../../lib/answerLink";
import { gameValue } from "../../lib/gameOrder";
import type { Game, GameResult, ResultRow } from "../../api/search";
export const logPageSize = collectionPageSize;
export type SampleRow = {
  row: ResultRow;
  result: GameResult;
  drill: number;
  label: string;
  // A display name may change as another identically named row arrives.
  key?: string;
};
/** Two taps while the first with/without request is pending share its work.
 * A failed first request never silently retries the other side. */
export function logReader(parent?: GameResult) {
  type Pair = {
    first: GameResult;
    controller: AbortController;
    work: Promise<Game[]>;
    readers: Set<AbortSignal>;
  };
  let pending: Pair | undefined;
  return async (
    item: SampleRow | TiedTarget,
    signal: AbortSignal,
    saved?: Game[],
    progress?: (batch: Game[]) => void,
    target?: () => number,
  ) => {
    if ("total" in item)
      return readTiedGames(item, signal, saved, progress, target);
    const peer =
      item.result === parent
        ? parent.counterpart
        : item.result === parent?.counterpart
          ? parent
          : undefined;
    if (
      !peer ||
      item.drill !== 0 ||
      saved?.length ||
      !canPairLogs(item.result, peer)
    )
      return loadGames(item, signal, saved, progress, undefined, target);
    signal.throwIfAborted();
    if (!pending) {
      const related = matchingLog(peer, peer.rows[0]) ? undefined : peer;
      const controller = new AbortController();
      pending = {
        first: item.result,
        controller,
        readers: new Set(),
        work: loadGames(item, controller.signal, saved, progress, related),
      };
    }
    const pair = pending;
    pair.readers.add(signal);
    function release() {
      pair.readers.delete(signal);
      if (!pair.readers.size && pending === pair) {
        pending = undefined;
        pair.controller.abort();
      }
    }
    signal.addEventListener("abort", release, { once: true });
    try {
      const first = await pair.work;
      signal.throwIfAborted();
      return pair.first === item.result ? first : loadGames(item, signal);
    } finally {
      signal.removeEventListener("abort", release);
      release();
    }
  };
}

export async function loadGames(
  { row, result, drill }: SampleRow,
  signal: AbortSignal,
  saved: Game[] = [],
  onProgress?: (verified: Game[]) => void,
  peer?: GameResult,
  target?: () => number,
) {
  // A verified prefix may be shown in chronological order. Only a complete
  // sample can enter the reusable log cache, charts, filters or exports.
  signal.throwIfAborted();
  const prior = !saved.length && matchingLog(result, row);
  const single =
    singleSample(result, true) ||
    !!streakSample(result) ||
    !!gameSample(result) ||
    !!observedSample(result);
  if (prior && (!single || sameGames(result, row, row.game_ids, prior)))
    return prior;
  if (
    single &&
    saved.length &&
    !sameGames(
      result,
      row,
      saved.map((g) => g.game_id),
      saved,
    )
  )
    throw new ApiRequestError(
      "The selected games changed. Run the question again.",
      "generation_changed",
    );
  const games = saved.slice();
  const seen = new Set(games.map((g) => g.game_id));
  const { generation, request } = result;
  for (;;) {
    signal.throwIfAborted();
    if (games.length)
      checkContinuation(
        Math.min(target?.() ?? Infinity, row.sample.performances) -
          games.length,
      );
    const input = {
      request,
      generation,
      drill,
      offset: games.length,
      page_size: logPageSize,
    };
    const both = { ...input, pair_logs: true };
    const page = await runSearch(
      peer && !games.length && !budgetError(both) ? both : input,
      signal,
    );
    if ("view" in page || !Array.isArray(page.rows[0]?.value))
      throw Error("Game details unavailable.");
    const match = page.rows[0];
    if (
      (single &&
        (!sameSample(result, page) ||
          !sameGames(
            result,
            row,
            match.game_ids,
            page.rows[0].value,
            games,
          ))) ||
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
      batch.length > logPageSize ||
      page.has_more !== count < row.sample.performances
    )
      throw Error("Incomplete game log.");
    signal.throwIfAborted();
    for (const game of batch) {
      if (seen.has(game.game_id)) throw Error("Duplicate game in this sample.");
      const expected = row.game_ids[games.length];
      if (expected !== undefined && game.game_id !== expected)
        throw new ApiRequestError(
          "The selected games changed. Run the question again.",
          "generation_changed",
        );
      seen.add(game.game_id);
      games.push(game);
    }
    if (peer && page.counterpart) {
      const expected = peer.rows[0],
        other = page.counterpart,
        partner = other.rows[0];
      if (
        page.has_more ||
        other.has_more ||
        other.generation !== peer.generation ||
        other.cutoff !== peer.cutoff ||
        other.drill !== 0 ||
        other.offset !== 0 ||
        JSON.stringify(other.request) !== JSON.stringify(peer.request) ||
        partner.player_id !== expected.player_id ||
        partner.team_id !== expected.team_id ||
        !Array.isArray(partner.value) ||
        partner.value.length !== expected.sample.performances ||
        partner.value.some(
          (game, i) => game.game_id !== expected.game_ids[i],
        ) ||
        games.some((game, i) => game.game_id !== row.game_ids[i])
      )
        throw new ApiRequestError(
          "The paired samples changed. Run the question again.",
          "generation_changed",
        );
      rememberLog(peer, expected, partner.value);
    }
    if (!page.has_more) break;
    if (count >= (target?.() ?? Infinity)) return games;
    onProgress?.(games.slice());
  }
  if (row.game_ids.some((id) => !seen.has(id)))
    throw Error("The full sample could not be verified.");
  rememberLog(result, row, games);
  return games;
}
export {
  gameValue,
  orderedGames,
  defaultLog,
  type LogView,
} from "../../lib/gameOrder";
// Games, wins and losses describe the sample, not points scored in a box.
function lineFields(result: GameResult) {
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
  if (first) return first;
  const condition = q.steps.find(
    (s) => "stat" in s && (!s.owner || s.owner === "subject"),
  );
  if (
    condition &&
    "stat" in condition &&
    (q.calculation === "count" ||
      (q.calculation === "record" &&
        Object.values(catalog).some((spec) => spec.metric === condition.stat)))
  )
    return condition.stat;
  const key = q.metric;
  return q.calculation === "record" || key === "win_pct" ? "pts" : key;
}
export function gameFields(
  result: GameResult,
  first = logMetric(result),
  columns?: string[],
  sort?: string,
) {
  const requested = lineFields(result);
  const promoted = [...new Set([first, ...requested])];
  const thresholds = result.request.steps.flatMap((s) =>
    "stat" in s &&
    (!s.owner || s.owner === "subject") &&
    Object.values(catalog).some((spec) => spec.metric === s.stat)
      ? [s.stat]
      : [],
  );
  const required = [...new Set([...promoted, ...thresholds])];
  // When a rate is the question, let fans see the shots behind it.
  // Keep the condition beside the rate. With only one free slot, show
  // attempts there and keep makes under More stats. Presets still win.
  const basis =
    promoted.length === 1 &&
    (first === "fg_pct" || first === "fg3_pct" || first === "ft_pct")
      ? catalog[first].inputs
      : [];
  const compact = basis.length
    ? [
        ...new Set([
          ...required,
          ...(required.length > 1 ? basis.toReversed() : basis),
        ]),
      ]
    : [...new Set([...required, "pts", "reb", "ast"])].slice(
        0,
        Math.max(3, required.length),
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
// A period result still uses the full game's win/loss. A lost quarter
// can belong to a win, so never pair the final result with a period score.
export function finalScore(g: Game) {
  const s = g.stats;
  const own = s?.period ? s.final_team_pts : s?.team_pts;
  const other = s?.period ? s.final_opp_pts : s?.opp_pts;
  if (
    typeof own !== "number" ||
    typeof other !== "number" ||
    !Number.isSafeInteger(own) ||
    !Number.isSafeInteger(other) ||
    own < 0 ||
    other < 0 ||
    own === other ||
    (own > other ? "W" : "L") !== g.wl
  )
    return "—";
  return own + "–" + other;
}
// Match on the original ID, since the ranked table can be reordered
// independently of the verified newest-first game log.
export function rankedMatchup(row: ResultRow, games?: Game[]) {
  if (!games || !row.group?.game || row.game_ids.length !== 1) return;
  const g = games.find((game) => game.game_id === row.group!.game);
  if (
    !g ||
    !g.opponent_team_abbr ||
    g.game_id !== row.game_ids[0] ||
    g.game_date !== row.sample.start_date ||
    (row.player_id != null
      ? g.player_id !== row.player_id
      : g.team_id !== row.team_id)
  )
    return;
  const score = finalScore(g);
  return (
    (g.venue === "away" ? "@ " : "vs ") +
    g.opponent_team_abbr +
    (g.venue === "neutral" ? " (neutral)" : "") +
    " · " +
    g.wl +
    (score === "—" ? "" : " " + score)
  );
}

export const gameLabel = (k: string) =>
  (
    ({
      minutes: "MIN",
      team_pts: "Team PTS",
      opp_pts: "Opp PTS",
      margin: "Margin",
      combined_pts: "Combined PTS",
      rest: "Rest (days)",
      rest_advantage: "Rest edge (days)",
      plus_minus: "±",
      fg_pct: "FG%",
      fg3_pct: "3P%",
      ft_pct: "FT%",
      fta_rate: "FTA/FGA",
      efg_pct: "eFG%",
      ts_pct: "TS%",
      double_double: "DD",
      triple_double: "TD",
      fg3m: "3PM",
      fg3a: "3PA",
    }) as Record<string, string>
  )[k] || k.toUpperCase();
export function gameCell(g: Game, k: string) {
  const v = gameValue(g, k);
  if (k === "double_double" || k === "triple_double")
    return v === 1 ? "Yes" : v === 0 ? "No" : "—";
  if (k === "minutes" && typeof g.stats?.appearance_seconds === "number")
    return basketballNumber(g.stats.appearance_seconds / 60);
  return typeof v === "number" && k === "minutes"
    ? basketballNumber(v)
    : gameStat(k, v, g.stats);
}
