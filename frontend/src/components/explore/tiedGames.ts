import { runSearch } from "../../api/client";
import { collectionPageSize } from "../../api/collectionBudget";
import { ApiRequestError } from "../../api/requestError";
import type { Game, GameRequest, GameResult } from "../../api/search";
import { budgetError } from "../../lib/answerLink";
import { gameValue } from "../../lib/gameOrder";
import { namedGames, sameGames, verifiedDrill } from "./singleSample";

export type TiedTarget = {
  label: "Tied games";
  key?: string;
  total: number;
  result: GameResult;
  request: GameRequest;
};

// The ranking alone decides membership. Look up its exact box lines once,
// retaining filters and the pinned generation. Never re-rank this subset.
export function tiedGames(result: GameResult): TiedTarget | undefined {
  const { request: q, rows } = result;
  if (
    rows.length < 2 ||
    rows.length > collectionPageSize ||
    !namedGames(result) ||
    q.minimum !== 1 ||
    q.game_ids?.length
  )
    return;
  const request: GameRequest = {
    ...q,
    rank: null,
    limit: undefined,
    include_ties: undefined,
    group_by: q.subject ?? "player",
    game_ids: rows.map((row) => row.game_ids[0]),
  };
  if (
    budgetError({
      request,
      generation: result.generation,
      drill: 0,
      offset: 0,
      page_size: collectionPageSize,
    })
  )
    return;
  return { result, label: "Tied games", total: rows.length, request };
}

export async function readTiedGames(
  { result, request, total }: TiedTarget,
  signal: AbortSignal,
): Promise<Game[]> {
  const page = await runSearch(
    {
      request,
      generation: result.generation,
      drill: 0,
      offset: 0,
      page_size: collectionPageSize,
    },
    signal,
  );
  signal.throwIfAborted();
  const changed = new ApiRequestError(
    "The selected games changed. Run the question again.",
    "generation_changed",
  );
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
  const games = row.value;
  const byId = new Map(result.rows.map((item) => [item.game_ids[0], item]));
  if (
    !Array.isArray(games) ||
    games.length !== total ||
    row.sample.games !== total ||
    row.sample.performances !== total ||
    new Set(row.game_ids).size !== total ||
    !sameGames(page, row, row.game_ids, games) ||
    !games.every((g) => {
      const original = byId.get(g.game_id);
      return (
        original &&
        sameGames(result, original, original.game_ids, [g]) &&
        gameValue(g, request.metric) === original.value
      );
    })
  )
    throw changed;
  return games;
}
