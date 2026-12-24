import { runSearch } from "../api/client";
import type { SearchResult } from "../api/study";
import { ApiRequestError } from "../api/requestError";
import type { SearchInput } from "../api/search";
import { shownLog } from "./search";

/** Count presentation records. Study evidence can contain multiple actions per final. */
export function countData(data: SearchResult) {
  if ("view" in data)
    return {
      count: data.support?.records.length ?? data.rows.length,
      total: data.support?.count ?? data.group_count,
    };
  const log = shownLog(data);
  if (log)
    return { count: log.games.length, total: log.group.sample.performances };
  const limit =
    data.request.calculation === "games" ? null : data.request.limit;
  return {
    count: data.rows.length,
    total: limit ? Math.min(limit, data.group_count) : data.group_count,
  };
}
export function isComplete(data: SearchResult) {
  const { count, total } = countData(data);
  return !data.has_more && !data.offset && count === total;
}
function mismatch(): never {
  throw new ApiRequestError(
    "The selection changed. Run the original question again.",
    "generation_changed",
  );
}

/** Fetch exactly one continuation. Never concatenate across scopes or generations.
 * An initial five-game preview is re-opened as a drill before collecting evidence.
 */
export async function extend(
  data: SearchResult,
  signal: AbortSignal,
  appendToPage = false,
): Promise<SearchResult> {
  if (isComplete(data)) return data;
  const { count, total } = countData(data);
  const log = "view" in data ? null : shownLog(data);
  const restart = (!appendToPage && data.offset > 0) || !!log?.preview;
  const offset = restart ? 0 : data.offset + count;
  const page = await runSearch(
    {
      request: data.request,
      generation: data.generation,
      offset,
      page_size: 50,
      ...("view" in data ? { view: data.view } : {}),
      drill: data.drill ?? (log?.preview ? 0 : undefined),
    },
    signal,
  );
  signal.throwIfAborted();
  const size = countData(page);
  if (
    page.generation !== data.generation ||
    page.cutoff !== data.cutoff ||
    JSON.stringify(page.request) !== JSON.stringify(data.request) ||
    page.offset !== offset ||
    page.group_count !== data.group_count ||
    size.total !== total ||
    !size.count ||
    offset + size.count > total ||
    page.has_more !== offset + size.count < total
  )
    mismatch();
  if ("view" in data) {
    if (
      !("view" in page) ||
      data.view !== page.view ||
      page.drill !== data.drill
    )
      mismatch();
    if (restart) return page;
    if (data.support) {
      if (!page.support) mismatch();
      return {
        ...data,
        support: {
          ...data.support,
          records: [...data.support.records, ...page.support.records],
        },
        has_more: page.has_more,
      };
    }
    return {
      ...data,
      rows: [...data.rows, ...page.rows],
      has_more: page.has_more,
    };
  }
  if (
    "view" in page ||
    page.drill !== (data.drill ?? (log?.preview ? 0 : null))
  )
    mismatch();
  if (restart) return page;
  if (log) {
    const more = shownLog(page);
    if (
      !more ||
      more.group.player_id !== log.group.player_id ||
      more.group.team_id !== log.group.team_id
    )
      mismatch();
    return {
      ...data,
      rows: [
        {
          ...log.group,
          game_ids: [...log.group.game_ids, ...more.group.game_ids],
          value: [...log.games, ...more.games],
        },
      ],
      has_more: page.has_more,
    };
  }
  return {
    ...data,
    rows: [...data.rows, ...page.rows],
    has_more: page.has_more,
  };
}

/** A hundred-row UI page is two bounded, ordered requests. It is never
 * sent to the engine as a limit, even for links, parent steps or drills. */
export async function displayPage(
  input: SearchInput,
  preference: number,
  signal: AbortSignal,
) {
  const size = input.page_size ?? preference;
  const first = await runSearch(
    { ...input, page_size: Math.min(size, 50) },
    signal,
  );
  const matrix = !("view" in first) && first.request.matchup?.kind === "matrix";
  if (
    !first.has_more ||
    (size !== 100 && !matrix) ||
    (!("view" in first) && shownLog(first)?.preview)
  )
    return size === 100 ? { ...first, page_size: 100 } : first;
  signal.throwIfAborted();
  const combined = await extend(first, signal, true);
  return { ...combined, page_size: size === 100 ? 100 : combined.page_size };
}
