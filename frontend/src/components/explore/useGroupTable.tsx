import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { SearchPage } from "../../api/search";
import type { SearchResult } from "../../api/study";
import { amount } from "../../lib/resultDisplay";
import { countData, isComplete } from "../../lib/collection";
import { shownLog } from "../../lib/search";
import { latestGames } from "../../lib/gameSeries";
import {
  canBrowseGroups,
  groupNames,
  groupPage,
  orderedGroups,
  type GroupSort,
  type TableOrder,
} from "../../lib/groupDisplay";
import { pageSizes } from "../../hooks/preferences";
import usePresentation from "../../hooks/usePresentation";
import { normalize } from "../builder/inputs";
import Icon from "./Icon";
import RetryButton from "../RetryButton";
import { useCollection } from "./collection";

// Resolve the canonical population before sorting, paging or searching.
// A partial collection is never grounds to replace the original answer.
export function useGroupSource(result: SearchResult, collect = false) {
  const source = useCollection(result, collect ? Infinity : 0);
  const enabled = canBrowseGroups(result);
  const full = enabled && isComplete(source.data);
  return {
    result,
    source,
    enabled,
    full,
    canonical: full ? source.data : result,
  };
}

/** Study sorts already run before server pagination. Other grouped
 * views use the same checked, serial collection as full exports. */
export default function useGroupTable(
  { result, source, enabled, full }: ReturnType<typeof useGroupSource>,
  plan: TableOrder,
  onPage: (page: SearchPage) => void,
  refresh: () => void,
) {
  const { data, error, retryAt, more, cancel, changed } = source;
  const [sort, order] = usePresentation<GroupSort | undefined>(
    result,
    "columnOrder",
    undefined,
  );
  const [start, go] = usePresentation(result, "groupOffset", result.offset);
  const [size, resize] = usePresentation(result, "groupSize", result.page_size);
  const [find, locate] = usePresentation(result, "locate", "");
  const [input, edit] = useState(find);
  const [showSearch, toggle] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  function closeFind() {
    edit("");
    locate("");
    toggle(false);
    choose(0);
    requestAnimationFrame(() =>
      trigger.current?.focus({ preventScroll: true }),
    );
  }
  const tools = useRef<HTMLDivElement>(null);
  const reveal = useRef(false);
  const [occurrence, choose] = usePresentation(result, "matchNumber", 0);
  const [browse, expand] = useState(false);
  const pending = enabled && !full && !!(sort || find || browse);
  const evidence = "view" in result && !!result.support;
  const sorted = useMemo(
    () => orderedGroups(data, sort, plan),
    [data, sort, plan],
  );
  const matches = useMemo(() => {
    if (!find || !full) return [];
    return groupNames(sorted, plan.source === data ? plan : undefined).flatMap(
      (label, i) => (normalize(label).includes(find) ? [i] : []),
    );
  }, [sorted, find, full, data, plan]);
  const at = matches[occurrence];
  // Locate the actual row, including on a 100-row page. Returning from
  // its evidence already has its own focus and scroll restoration.
  useLayoutEffect(() => {
    if (!reveal.current || pending) return;
    reveal.current = false;
    if (at == null) return;
    const row = tools.current
      ?.closest(".researchEvidence")
      ?.querySelector<HTMLElement>(
        evidence ? 'article[aria-current="true"]' : 'tr[aria-current="true"]',
      );
    const focus = row?.querySelector<HTMLButtonElement>(
      evidence ? ".boxLink" : "th button",
    );
    focus?.focus({ preventScroll: true });
    (focus ?? row)?.scrollIntoView?.({ block: "center", inline: "nearest" });
  });
  const offset = at != null ? Math.floor(at / size) * size : start;
  const current = useMemo(() => {
    if (!full) return result;
    // Meeting order follows the question. Preserve both source locators
    // on the displayed page without adding presentation state to exports.
    if ("view" in data && "view" in sorted && sorted !== data)
      return groupPage(
        {
          ...sorted,
          rows: sorted.rows.map((row) => ({
            ...row,
            drill_index: row.drill_index ?? data.rows.indexOf(row),
          })),
        },
        offset,
        size,
      );
    return groupPage(sorted, offset, size);
  }, [data, sorted, full, offset, size, result]);
  const total = countData(data).total;
  const study = "view" in result;
  const log = !study && !!shownLog(result);
  function move(page: SearchPage) {
    // Keep server sorting and link semantics for studies and ordinary paging.
    if (!full || (study && result.order_by !== page.order_by)) {
      onPage(page);
      return;
    }
    locate("");
    choose(0);
    go(page.offset ?? 0);
    resize(page.page_size ?? size);
  }
  function sortBy(column?: string, label = "") {
    order(
      column
        ? {
            column,
            label,
            ascending:
              sort?.column === column ? !sort.ascending : column === "name",
          }
        : undefined,
    );
    go(0);
    choose(0);
    if (column && !full) more();
  }
  function stop() {
    reveal.current = false;
    cancel();
    order(undefined);
    expand(false);
    locate("");
    go(result.offset);
  }
  // A short answer needs no toolbar until someone sorts or searches.
  // Keep the field and the match live when restoring the original order.
  const searching = showSearch || !!(sort || input || find);
  const findButton = enabled &&
    !sort &&
    (total > 10 || evidence || current.has_more || !!current.offset) && (
      <button
        type="button"
        ref={trigger}
        className="findGroup"
        aria-label="Find in results"
        aria-expanded={searching}
        onClick={() => (searching ? closeFind() : toggle(true))}
        disabled={pending}
      >
        <Icon name="search" size={15} /> <span>Find</span>
      </button>
    );
  const dateRows = "view" in data ? !data.order_by && plan.study : plan.game;
  function expandRows() {
    if (dateRows) go(0);
    expand(true);
    more();
  }
  const showTools = searching || pending || ((evidence || dateRows) && !full);
  const pageSelector = enabled && !study && total > 10 && (
    <label className="researchRows">
      {size} rows <Icon name="down" size={13} />
      <select
        aria-label="Rows per page"
        disabled={pending}
        value={size}
        onChange={(e) =>
          move({
            request: result.request,
            generation: result.generation,
            offset: 0,
            page_size: Number(e.target.value),
          })
        }
      >
        {[...new Set([size, ...pageSizes])]
          .sort((a, b) => a - b)
          .map((n) => (
            <option value={n} key={n}>
              {n}
            </option>
          ))}
      </select>
    </label>
  );
  const controls = enabled && !!showTools && (
    <div className="explore groupTools" ref={tools}>
      <div className="spread">
        {searching && (
          <form
            className="leaderFind"
            onSubmit={(e) => {
              e.preventDefault();
              const query = normalize(input);
              reveal.current = !!query;
              choose(
                find === query && matches.length
                  ? (occurrence + 1) % matches.length
                  : 0,
              );
              locate(query);
              if (!full && query) more();
            }}
          >
            <input
              type="search"
              autoFocus={showSearch}
              onKeyDown={(e) => {
                if (!pending && e.key === "Escape") {
                  e.preventDefault();
                  closeFind();
                }
              }}
              disabled={pending}
              aria-label="Find in results"
              placeholder="Find in results"
              value={input}
              onChange={(e) => {
                edit(e.target.value);
                if (!e.target.value.trim()) locate("");
              }}
            />
            <button type="submit" disabled={!input.trim() || pending}>
              {matches.length > 1 && find === normalize(input)
                ? "Next match"
                : "Find"}
            </button>
            {!pending && !sort && (
              <button type="button" onClick={closeFind} aria-label="Close find">
                <Icon name="clear" size={17} />
              </button>
            )}
          </form>
        )}
        {(evidence || dateRows) && !full && !pending && (
          <button type="button" onClick={expandRows}>
            {dateRows
              ? "Sort all " + amount(total) + " games by date"
              : "Load all " + amount(total) + " records"}
          </button>
        )}
      </div>
      {pending ? (
        <div role={error ? "alert" : "status"}>
          {error ||
            "Checking the full result · " +
              (data.offset ? 0 : countData(data).count) +
              " of " +
              total}
          {changed ? (
            <button onClick={refresh}>Run on latest data</button>
          ) : error || !source.requested ? (
            <RetryButton
              until={retryAt}
              onClick={() => more()}
              label="Resume"
            />
          ) : null}
          <button onClick={stop}>Cancel</button>
        </div>
      ) : (
        <>
          {find && (
            <p role="status">
              {matches.length
                ? "Match " +
                  (occurrence + 1) +
                  " of " +
                  matches.length +
                  " · Row " +
                  (at + 1) +
                  " of " +
                  total
                : "No matches within these results."}
            </p>
          )}
          {sort && (
            <p role="status">
              Sorted by {sort.label} ·{" "}
              {sort.ascending ? "ascending" : "descending"}.{" "}
              {!log && !dateRows && "Original ranks retained. "}Unknown values
              last. <button onClick={() => sortBy()}>Restore order</button>
            </p>
          )}
        </>
      )}
    </div>
  );
  return {
    headerTools:
      pageSelector || findButton ? (
        <span className="researchActions">
          {pageSelector}
          {findButton}
        </span>
      ) : null,
    controls,
    expandRows,
    full,
    pending,
    current,
    collection: source,
    selection: full ? sorted : data,
    move,
    highlight: at == null ? undefined : at - offset,
    sorting:
      enabled && !study
        ? {
            sort: full
              ? (sort ?? (dateRows ? latestGames : undefined))
              : undefined,
            sortBy,
          }
        : undefined,
  };
}
