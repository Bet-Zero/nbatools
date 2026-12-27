import { runSearch } from "../../api/client";
import {
  checkContinuation,
  collectionPageSize,
} from "../../api/collectionBudget";
import { ApiRequestError } from "../../api/requestError";
import type { Game, GameRequest, GameResult } from "../../api/search";
import { budgetError } from "../../lib/answerLink";
import { gameValue } from "../../lib/gameOrder";
import { namedMark, sameGames, verifiedDrill } from "./singleSample";

export type TiedTarget = {
  label: "Tied games";
  key?: string;
  total: number;
  result: GameResult;
  requests: GameRequest[];
};

// A single named high or low may include more than one ranking page.
// Bound automatic work to two pages of box lines. Larger rankings retain
// their own controls and must not turn into a log after a sort or export.
export function canLogTies(result: GameResult) {
  const q = result.request;
  return (
    result.drill == null &&
    result.group_count >= 2 &&
    result.group_count <= 2 * collectionPageSize &&
    q.minimum === 1 &&
    !q.game_ids?.length &&
    !!namedMark(result)
  );
}

// Collect the ranking before picking dates. Only its actual game IDs
// participate, including when further games may yet qualify.
export function tiedGames(result: GameResult): TiedTarget | undefined {
  if (result.has_more || !canLogTies(result)) return;
  const rows = result.rows;
  const ranked =
    rows.length > collectionPageSize
      ? rows.toSorted(
          (a, b) =>
            b.sample.start_date!.localeCompare(a.sample.start_date!) ||
            b.game_ids[0].localeCompare(a.game_ids[0]),
        )
      : rows;
  const requests: GameRequest[] = [];
  for (let start = 0; start < rows.length; start += collectionPageSize) {
    const q = result.request;
    const request: GameRequest = {
      ...q,
      rank: null,
      limit: undefined,
      include_ties: undefined,
      group_by: q.subject ?? "player",
      game_ids: ranked
        .slice(start, start + collectionPageSize)
        .map((r) => r.game_ids[0]),
    };
    if (budgetError(input(result, request))) return;
    requests.push(request);
  }
  return { result, label: "Tied games", total: rows.length, requests };
}

function input(r: GameResult, request: GameRequest) {
  return {
    request,
    generation: r.generation,
    drill: 0,
    offset: 0,
    page_size: collectionPageSize,
  };
}

export async function readTiedGames(
  { result, requests, total }: TiedTarget,
  signal: AbortSignal,
  saved: Game[] = [],
  onProgress?: (games: Game[]) => void,
  target?: () => number,
): Promise<Game[]> {
  const games = saved.slice();
  const changed = new ApiRequestError(
    "The selected games changed. Run the question again.",
    "generation_changed",
  );
  const byId = new Map(result.rows.map((item) => [item.game_ids[0], item]));
  for (const [i, request] of requests.entries()) {
    const ids = new Set(request.game_ids!);
    const offset = i * collectionPageSize;
    signal.throwIfAborted();
    let batch: Game[];
    if (saved.length > offset) {
      batch = saved.slice(offset, offset + ids.size);
    } else {
      if (offset) checkContinuation(total - offset);
      const page = await runSearch(input(result, request), signal);
      signal.throwIfAborted();
      if (
        "view" in page ||
        page.drill !== 0 ||
        page.offset !== 0 ||
        page.has_more ||
        page.generation !== result.generation ||
        page.cutoff !== result.cutoff ||
        page.definition_version !== result.definition_version ||
        page.complete !== true ||
        page.excluded ||
        page.rank_complete === false ||
        JSON.stringify(page.request.game_ids) !==
          JSON.stringify(request.game_ids) ||
        JSON.stringify({ ...page.request, game_ids: undefined }) !==
          JSON.stringify({ ...request, game_ids: undefined }) ||
        !verifiedDrill(page)
      )
        throw changed;
      const [row] = page.rows;

      if (
        !Array.isArray(row.value) ||
        row.sample.games !== ids.size ||
        row.sample.performances !== ids.size ||
        !sameGames(page, row, row.game_ids, row.value)
      )
        throw changed;
      batch = row.value;
    }
    if (
      batch.length !== ids.size ||
      !batch.every((g, j) => {
        const original = byId.get(g.game_id);
        const prior = j ? batch[j - 1] : games[offset - 1];
        return (
          ids.delete(g.game_id) &&
          (!prior || prior.game_date >= g.game_date) &&
          original &&
          sameGames(result, original, original.game_ids, [g]) &&
          gameValue(g, request.metric) === original.value
        );
      })
    )
      throw changed;
    if (saved.length <= offset) {
      games.push(...batch);
      if (games.length >= (target?.() ?? Infinity)) break;
      if (games.length < total) onProgress?.(games.slice());
    }
  }
  return games;
}
