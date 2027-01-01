import { sameFields } from "../api/sameFields";
import { collectionPageSize } from "../api/collectionBudget";
import { runSearch } from "../api/client";
import type { SearchResult } from "../api/study";
import { ApiRequestError } from "../api/requestError";
import type { SearchInput } from "../api/search";
import { shownLog } from "./search";
import { byGame, studySeries } from "./gameSeries";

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
    data.request.calculation === "games" || data.request.include_ties
      ? null
      : data.request.limit;
  return {
    count: data.rows.length,
    total: limit ? Math.min(limit, data.group_count) : data.group_count,
  };
}
/** Certainty about the population is independent of page completeness. */
export function completePopulation(r: SearchResult) {
  return (
    r.complete !== false &&
    r.membership_complete !== false &&
    r.rank_complete !== false &&
    !r.possible_entrants?.length &&
    !r.additional_possible_groups &&
    ("view" in r
      ? !r.withheld?.length
      : r.display_complete !== false && !r.excluded && !r.context_only)
  );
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
      page_size: collectionPageSize,
      ...("view" in data ? { view: data.view, order_by: data.order_by } : {}),
      drill: data.drill ?? (log?.preview ? 0 : undefined),
    },
    signal,
  );
  signal.throwIfAborted();
  const size = countData(page);
  if (
    page.generation !== data.generation ||
    page.cutoff !== data.cutoff ||
    !sameFields(page.request, data.request) ||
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
      data.order_by !== page.order_by ||
      page.drill !== data.drill
    )
      mismatch();
    const dates = studySeries(data);
    if (dates && !studySeries(page)) mismatch();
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
    const rows = [...data.rows, ...page.rows];
    if (
      data.order_by &&
      new Set(rows.map((x) => x.drill_index)).size !== rows.length
    )
      mismatch();
    const joined = { ...data, rows, has_more: page.has_more };
    if (dates && !studySeries(joined)) mismatch();
    return joined;
  }
  if (
    "view" in page ||
    page.drill !== (data.drill ?? (log?.preview ? 0 : null))
  )
    mismatch();
  const series = byGame(data);
  if (series && !byGame(page)) mismatch();
  if (restart) return page;
  if (log) {
    const more = shownLog(page);
    if (
      !more ||
      more.group.player_id !== log.group.player_id ||
      more.group.team_id !== log.group.team_id
    )
      mismatch();
    const games = [...log.games, ...more.games];
    const ids = [...log.group.game_ids, ...more.group.game_ids];
    // A paired drill contributes one oriented side per final. The rule
    // does not apply to player or action logs with several entries per game.
    if (
      data.request.matchup &&
      (more.group.label !== log.group.label ||
        ids.length !== games.length ||
        new Set(ids).size !== ids.length ||
        games.some(
          (g, i) =>
            ids[i] !== g.game_id ||
            (log.group.team_id != null && g.team_id !== log.group.team_id),
        ))
    )
      mismatch();
    return {
      ...data,
      rows: [
        {
          ...log.group,
          game_ids: ids,
          value: games,
        },
      ],
      has_more: page.has_more,
    };
  }
  const joined = {
    ...data,
    rows: [...data.rows, ...page.rows],
    has_more: page.has_more,
  };
  if (series && !byGame(joined)) mismatch();
  return joined;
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
    { ...input, page_size: Math.min(size, collectionPageSize) },
    signal,
  );
  if (
    !first.has_more ||
    size !== 100 ||
    (!("view" in first) && shownLog(first)?.preview)
  )
    return size === 100 ? { ...first, page_size: 100 } : first;
  signal.throwIfAborted();
  const combined = await extend(first, signal, true);
  return { ...combined, page_size: size === 100 ? 100 : combined.page_size };
}

/** If every group is already here, a display change needs no new request.
 * The canonical ordinal breaks ties and is also the only drill locator. */
export function localStudyPage(
  current: SearchResult | undefined,
  input: SearchInput,
) {
  if (
    !current ||
    !("view" in current) ||
    !("request" in input) ||
    current.request !== input.request ||
    current.view !== input.view ||
    input.generation !== current.generation ||
    input.drill != null ||
    current.drill != null ||
    input.offset ||
    !isComplete(current) ||
    (input.page_size ?? current.page_size) < current.rows.length
  )
    return;
  const key = input.order_by?.replace(/^-/, "");
  if (key && !Object.hasOwn(current.columns, key)) return;
  const direction = input.order_by?.startsWith("-") ? -1 : 1;
  const rows = current.rows.map((row, i) => ({
    ...row,
    drill_index: row.drill_index ?? i,
  }));
  rows.sort((a, b) => {
    const x = key ? a.values[key] : null,
      y = key ? b.values[key] : null;
    const order =
      x == null || y == null
        ? Number(x == null) - Number(y == null)
        : direction * (x > y ? 1 : x < y ? -1 : 0);
    return order || a.drill_index - b.drill_index;
  });
  return {
    ...current,
    order_by: input.order_by,
    page_size: input.page_size ?? current.page_size,
    rows: key ? rows : rows.map((row) => ({ ...row, drill_index: undefined })),
  };
}

/** Select display rows without changing the population or its denominators. */
export function exportSelection(
  data: SearchResult,
  from: number,
  to: number,
): SearchResult {
  if ("view" in data)
    return data.support
      ? {
          ...data,
          support: {
            ...data.support,
            records: data.support.records.slice(from, to),
          },
        }
      : {
          ...data,
          rows: data.rows.slice(from, to),
          // The card can preview leaders outside a sorted page. Their full
          // rows do not belong in the recipient's explicitly selected data.
          leaders:
            from === 0 && to === data.rows.length ? data.leaders : undefined,
        };
  const log = shownLog(data);
  const rows = data.rows.slice(from, to);
  const teams = new Set(rows.map((r) => r.team_id));
  return {
    ...data,
    counterpart: undefined,
    ...(!log &&
      to - from !== data.rows.length && {
        comparison: undefined,
        differences: undefined,
        ...(data.matchup?.cells && {
          matchup: {
            ...data.matchup,
            cells: data.matchup.cells.filter((c) => teams.has(c.team)),
          },
        }),
      }),
    rows: log
      ? [
          {
            ...log.group,
            game_ids: log.games.slice(from, to).map((g) => g.game_id),
            value: log.games.slice(from, to),
          },
        ]
      : rows,
  };
}
