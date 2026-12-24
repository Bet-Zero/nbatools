import type { ColumnId, GameResult, ResultRow } from "../api/search";
import type { SearchResult } from "../api/study";
import { name } from "./studyDisplay";
import { fileRow } from "./exportEvidence";
import { countData, isComplete } from "./collection";
import { shownLog } from "./search";
import { orderedGames } from "./gameOrder";

export type GroupSort = { column: string; label: string; ascending: boolean };

export function groupIdentity(row: ResultRow) {
  return (
    row.label ||
    [row.player_name || row.team_name, row.venue].filter(Boolean).join(" · ") ||
    "All matches"
  );
}

export function canBrowseGroups(r: SearchResult) {
  return (
    countData(r).total > 1 &&
    ("view" in r
      ? !!r.support || r.drill == null
      : !r.matchup && (r.drill == null || !!shownLog(r)))
  );
}

export function groupNames(r: SearchResult) {
  if ("view" in r && r.support)
    return r.support.records.map(({ stage, game, action, rating }) =>
      [
        stage,
        game?.game_date,
        game?.game_id,
        game?.team_abbr,
        game?.opponent_team_abbr,
        game?.player_name,
        action?.player_name,
        action?.passer_name,
        action?.action_type,
        action?.area,
        rating && name(rating),
      ]
        .filter(Boolean)
        .join(" "),
    );
  const log = "view" in r ? null : shownLog(r);
  if (log)
    return log.games.map((g) =>
      [
        g.game_date,
        g.team_abbr,
        g.opponent_team_abbr,
        g.player_name,
        g.game_id,
      ].join(" "),
    );
  return "view" in r
    ? r.rows.map((row) => name(row))
    : r.rows.map((row) =>
        [
          groupIdentity(row),
          row.player_name,
          row.team_name,
          ...(row.team_abbrs || []),
          row.player_id,
          row.team_id,
        ]
          .filter(Boolean)
          .join(" "),
      );
}

function value(result: GameResult, item: ResultRow, column: string) {
  if (column === "name") return groupIdentity(item);
  // A possible value or a verified-only count isn't an exact sort key.
  // Keep these rows, in their original order, after known values.
  const row = fileRow(result, item);
  const e = row.evidence;
  const sample = row.sample;
  switch (column) {
    case "performances":
      return e?.sample_complete === false ? null : sample.performances;
    case "total":
      return e?.uncertain_measures.includes("total_" + result.request.metric)
        ? null
        : sample.total;
    case "minutes":
      return e?.sample_complete === false ? null : sample.totals?.minutes;
    case "value":
      if (Array.isArray(row.value))
        return e?.sample_complete === false ? null : sample.performances;
      return row.value;
    default:
      return row.values?.[column as ColumnId];
  }
}

/** Presentation only. Never feed a sort, page, or name match back into
 * qualification. Every row retains its original drill locator and rank. */
export function orderedGroups(
  data: SearchResult,
  sort?: GroupSort,
): SearchResult {
  if (!sort || "view" in data || !canBrowseGroups(data) || !isComplete(data))
    return data;
  const display_order = sort.label + (sort.ascending ? " asc" : " desc");
  const log = shownLog(data);
  if (log) {
    const games = orderedGames(log.games, {
      sort: sort.column,
      asc: sort.ascending,
      venue: "",
    });
    return {
      ...data,
      display_order,
      rows: [
        { ...log.group, value: games, game_ids: games.map((g) => g.game_id) },
      ],
    };
  }
  const rows = data.rows.map((row, index) => ({
    row: { ...row, drill_index: row.drill_index ?? index },
    key: value(data, row, sort.column),
  }));
  rows.sort(({ row: a, key: x }, { row: b, key: y }) => {
    if (x == null || y == null)
      return (
        Number(x == null) - Number(y == null) || a.drill_index - b.drill_index
      );
    const direction =
      typeof x === "string" && typeof y === "string"
        ? x.localeCompare(y, "en", { numeric: true })
        : x < y
          ? -1
          : x > y
            ? 1
            : 0;
    return (
      direction * (sort.ascending ? 1 : -1) || a.drill_index - b.drill_index
    );
  });
  return {
    ...data,
    rows: rows.map(({ row }) => row),
    display_order,
  };
}

export function groupPage(
  r: SearchResult,
  offset: number,
  size: number,
): SearchResult {
  if (!canBrowseGroups(r) || !isComplete(r)) return r;
  const page = {
    offset,
    page_size: size,
    has_more: offset + size < countData(r).total,
  };
  if (!offset && !page.has_more && size === r.page_size) return r;
  if ("view" in r && r.support)
    return {
      ...r,
      ...page,
      support: {
        ...r.support,
        records: r.support.records.slice(offset, offset + size),
      },
    };
  if (!("view" in r)) {
    const log = shownLog(r);
    if (log) {
      const games = log.games.slice(offset, offset + size);
      return {
        ...r,
        ...page,
        rows: [
          { ...log.group, value: games, game_ids: games.map((g) => g.game_id) },
        ],
      };
    }
  }
  const slice = { ...r, ...page };
  slice.rows = r.rows.slice(offset, offset + size);
  return slice;
}
