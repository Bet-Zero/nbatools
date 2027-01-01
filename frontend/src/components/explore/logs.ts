import { scoreField } from "../../lib/scoreField";
import { dateCredit } from "../../lib/studyGameField";
import { gameContext } from "../../lib/gameContext";
import { metricLabels, type Step } from "../../api/search";
import { sameFields } from "../../api/sameFields";
import { inGroup } from "./appearance";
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
import { gameValue, lineFields, logMetric } from "../../lib/gameOrder";
export { logMetric } from "../../lib/gameOrder";
import type { Game, GameResult, ResultRow } from "../../api/search";
export const logPageSize = collectionPageSize;
export type SampleRow = {
  row: ResultRow;
  result: GameResult;
  drill: number;
  label: string;
  presence?: "with" | "without";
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

function matchesGroup(result: GameResult, row: ResultRow, page: GameResult) {
  const [drilled] = page.rows;
  return (
    page.rows.length === 1 &&
    page.group_count === result.group_count &&
    page.complete === result.complete &&
    (!result.excluded ||
      (page.excluded === result.excluded &&
        page.display_complete === result.display_complete &&
        page.rank_complete === result.rank_complete &&
        row.rank === drilled.rank &&
        row.tied === drilled.tied)) &&
    page.membership_complete === result.membership_complete &&
    page.definition_version === result.definition_version &&
    sameFields(row.group, drilled.group) &&
    sameFields(row.evidence, drilled.evidence) &&
    sameFields(row.sample, drilled.sample)
  );
}
function matchesCredit(
  result: GameResult,
  row: ResultRow,
  game: Game,
  i: number,
) {
  return (
    inGroup(
      game,
      result.request.period,
      row.group,
      result.request.split_by_player,
    ) &&
    (row.player_id != null
      ? game.player_id === row.player_id &&
        (!row.player_name ||
          !game.player_name ||
          game.player_name === row.player_name)
      : row.team_id == null || game.team_id === row.team_id) &&
    (!row.game_ids[i] || game.game_id === row.game_ids[i])
  );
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
  if (prior && sameGames(result, row, row.game_ids, prior)) return prior;
  if (
    saved.length &&
    (new Set(saved.map((g) => g.game_id)).size !== saved.length ||
      (single
        ? !sameGames(
            result,
            row,
            saved.map((g) => g.game_id),
            saved,
          )
        : saved.some((g, i) => !matchesCredit(result, row, g, i))))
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
      (!single && !matchesGroup(result, row, page)) ||
      page.drill !== drill ||
      page.offset !== games.length ||
      page.cutoff !== result.cutoff ||
      match.player_id !== row.player_id ||
      match.team_id !== row.team_id ||
      match.sample.performances !== row.sample.performances ||
      !sameFields(page.request, request)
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
      if (!single && !matchesCredit(result, row, game, games.length))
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
        !matchesGroup(peer, expected, other) ||
        other.cutoff !== peer.cutoff ||
        other.drill !== 0 ||
        other.offset !== 0 ||
        !sameFields(other.request, peer.request) ||
        partner.player_id !== expected.player_id ||
        partner.team_id !== expected.team_id ||
        !Array.isArray(partner.value) ||
        partner.value.length !== expected.sample.performances ||
        !sameGames(peer, expected, expected.game_ids, partner.value) ||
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
/** Preserve every requested field before the inputs used to explain it.
 * A compact log has three initial stat slots. Attempts can verify a rate
 * when the condition uses the second slot. */
export function compactFields(promoted: string[], thresholds: string[]) {
  const required = [...new Set([...promoted, ...thresholds])];
  const first = promoted[0];
  const basis =
    promoted.length === 1 &&
    (first === "fg_pct" ||
      first === "fg3_pct" ||
      first === "ft_pct" ||
      first === "ts_pct" ||
      first === "efg_pct" ||
      first === "fta_rate")
      ? catalog[first].inputs
      : [];
  return basis.length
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
}
// A game can have three distinct credits for the same stat. Side-qualified
// inputs travel under their own wire keys. A predicate, including one in
// an OR/NOT expression, is never a substitute for an observed box credit.
export function conditionFields(
  steps: Step[] = [],
  subject?: string,
  period?: string | null,
) {
  const fields = new Set<string>();
  function visit(step: Step) {
    if ("op" in step) step.conditions.forEach(visit);
    if (!("stat" in step)) return;
    // Final is already in every period log. A period margin needs
    // that period's own score alongside it, even inside OR or NOT.
    if (
      step.stat === "abs_margin" ||
      (step.stat === "margin" && (period || step.owner !== "opponent"))
    ) {
      fields.add(period ? "period_result" : step.stat);
      return;
    }
    const prefix =
      step.owner === "opponent"
        ? "opp_"
        : step.owner === "team" && subject !== "team"
          ? "team_"
          : "";
    if (
      prefix ||
      scoreField(step.stat) ||
      gameContext(step.stat) ||
      Object.values(catalog).some((spec) => spec.metric === step.stat)
    )
      fields.add(prefix + step.stat);
  }
  steps.forEach(visit);
  return [...fields];
}

export function boxSide(key: string) {
  if (!key.startsWith("team_") && !key.startsWith("opp_")) return;
  const stat = key.slice(key.indexOf("_") + 1);
  if (Object.hasOwn(metricLabels, stat))
    return {
      stat,
      opponent: key.startsWith("opp_"),
      name: key.startsWith("opp_") ? "Opp" : "Team",
    };
}
export function gameFields(
  result: GameResult,
  first: string = logMetric(result),
  columns?: string[],
  sort?: string,
) {
  const requested = lineFields(result);
  const q = result.request;
  const countPeriod =
    q.calculation === "count" &&
    q.period &&
    (first === "abs_margin" || first === "margin");
  const promoted = [
    ...new Set([countPeriod ? "period_result" : first, ...requested]),
  ];
  const thresholds = conditionFields(q.steps, q.subject, q.period);
  // Counts and records use an internal sample metric. Put the values
  // explaining inclusion before it, not before an explicitly requested stat.
  const sampleOnly =
    !requested.length &&
    (["record", "wins", "losses", "count"].includes(q.calculation) ||
      q.metric === "win_pct");
  const compact =
    sampleOnly && thresholds.length
      ? compactFields(thresholds, promoted)
      : compactFields(promoted, thresholds);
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
  const matches = games.filter(
    (game) =>
      game.game_id === row.group!.game &&
      (row.player_id != null
        ? game.player_id === row.player_id
        : game.team_id === row.team_id),
  );
  const g = matches[0],
    mark = row.performance;
  if (
    matches.length !== 1 ||
    !g?.opponent_team_abbr ||
    g.game_id !== row.game_ids[0] ||
    g.game_date !== row.sample.start_date ||
    (row.sample.end_date && row.sample.end_date !== g.game_date) ||
    (row.group.team != null && row.group.team !== g.team_id) ||
    (row.group.opponent != null && row.group.opponent !== g.opponent_team_id) ||
    (row.club &&
      (row.club.team_id !== g.team_id || row.club.team_abbr !== g.team_abbr)) ||
    (row.team_abbrs?.length && !row.team_abbrs.includes(g.team_abbr)) ||
    (mark &&
      (mark.game_id !== g.game_id ||
        mark.team_id !== g.team_id ||
        mark.opponent_team_id !== g.opponent_team_id ||
        mark.wl !== g.wl))
  )
    return;
  return matchupResult(g);
}
export function matchupResult(g: Game) {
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

export function gameLabel(k: string): string {
  const side = boxSide(k);
  if (side) return side.name + " " + gameLabel(side.stat);
  const context = gameContext(k) ?? dateCredit(k);
  if (context) return context.log;
  return (
    (
      {
        minutes: "MIN",
        margin: "Margin",
        combined_pts: "Combined PTS",
        abs_margin: "Gap",
        final_margin: "Final margin",
        final_abs_margin: "Final winning margin",
        final_team_pts: "Final team PTS",
        final_opp_pts: "Final opponent PTS",
        game_pts: "Full game PTS",
        period_result: "Period result",
        appearance_seconds: "Time played (seconds)",
        role: "Role",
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
      } as Record<string, string>
    )[k] || k.replaceAll("_", " ").toUpperCase()
  );
}
export function gameCell(g: Game, k: string) {
  const v = gameValue(g, k);
  if (k === "role")
    return v === "starter" ? "Starter" : v === "bench" ? "Bench" : "—";
  if (k === "period_result" && v && g.stats?.period) {
    const { team_pts: x, opp_pts: y } = g.stats;
    if (
      typeof x === "number" &&
      typeof y === "number" &&
      x >= 0 &&
      y >= 0 &&
      Number.isSafeInteger(x) &&
      Number.isSafeInteger(y) &&
      (x === y ? "T" : x > y ? "W" : "L") === v
    )
      return v + " " + x + "–" + y;
  }
  if (k === "double_double" || k === "triple_double")
    return v === 1 ? "Yes" : v === 0 ? "No" : "—";
  if (k === "minutes" && typeof g.stats?.appearance_seconds === "number")
    return basketballNumber(g.stats.appearance_seconds / 60);
  return typeof v === "number" && k === "minutes"
    ? basketballNumber(v)
    : gameStat(k, v, g.stats);
}
