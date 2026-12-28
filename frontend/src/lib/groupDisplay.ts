import type { ColumnId, GameResult, ResultRow } from "../api/search";
import type { SearchResult } from "../api/study";
import { name } from "./studyDisplay";
import { fileRow } from "./exportEvidence";
import { countData, isComplete } from "./collection";
import { groups, shownLog, namesFor, splitPhrase } from "./search";
import { differencesInOrder, firstOperand } from "./splitDifference";
import { combinedClubs, orderedGames } from "./gameOrder";

export type GroupSort = { column: string; label: string; ascending: boolean };

const monthName = new Intl.DateTimeFormat("en-US", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
export function timeLabel(key: "month" | "season", raw: string) {
  if (key === "month" && /^\d{4}-(0[1-9]|1[0-2])$/.test(raw))
    return monthName.format(new Date(raw + "-01T00:00:00Z"));
  return key === "season" ? raw.replace("-", "–") : raw;
}

/** A single chronology, never an alternate sort for a ranking, page or drill. */
export function chronology(r: GameResult) {
  const q = r.request;
  const by = groups(q).filter((k) => k !== (q.subject ?? "player"));
  const [key] = by;
  if (
    r.drill != null ||
    q.rank ||
    q.sequence ||
    q.split_by_player ||
    q.matchup ||
    by.length !== 1 ||
    (key !== "month" && key !== "season") ||
    !isComplete(r) ||
    r.rows.length !== r.group_count ||
    !r.rows.length
  )
    return;
  const ids = new Set(
    r.rows.map((row) => (q.subject === "team" ? row.team_id : row.player_id)),
  );
  const names = r.rows.map((row) => String(row.group?.[key] ?? ""));
  if (
    ids.size !== 1 ||
    new Set(names).size !== names.length ||
    !names.every((s) =>
      key === "month"
        ? /^\d{4}-(0[1-9]|1[0-2])$/.test(s)
        : /^\d{4}-\d{2}$/.test(s),
    )
  )
    return;
  const points = r.rows
    .map((row, i) => {
      const raw = names[i];
      const [year, month] = raw.split("-").map(Number);
      return {
        row,
        label: timeLabel(key, raw),
        order: key === "month" ? year * 12 + month : year,
      };
    })
    .sort((a, b) => a.order - b.order);
  return { key, points };
}

// Describe only holes between verified groups. An absent result does not
// establish a missed game, an injury, a zero value or a data outage.
export function calendarGaps({
  key,
  points,
}: NonNullable<ReturnType<typeof chronology>>) {
  const label = (order: number) => {
    if (key === "season") return order + "–" + String(order + 1).slice(-2);
    const month = new Date(
      Date.UTC(Math.floor((order - 1) / 12), (order - 1) % 12),
    );
    return monthName.format(month);
  };
  const gaps: string[] = [];
  let count = 0;
  for (let i = 1; i < points.length; i++) {
    const from = points[i - 1].order + 1;
    const to = points[i].order - 1;
    if (to < from) continue;
    gaps.push(
      from === to ? label(from) : label(from) + " through " + label(to),
    );
    count += to - from + 1;
  }
  if (!count) return "";
  if (gaps.length > 2)
    return count + " intervening " + key + "s without results";
  return (
    (count === 1 ? "No result for " : "No results for ") +
    new Intl.ListFormat("en").format(gaps)
  );
}

export function teammateSplit(q: GameResult["request"]) {
  const ids = q.subject === "team" ? q.team_ids : q.player_ids;
  return (
    !!q.split_by_player &&
    ids?.length === 1 &&
    groups(q).join() === (q.subject ?? "player")
  );
}

export function groupIdentity(row: ResultRow, result?: GameResult) {
  const clubs = combinedClubs(row, result);
  if (clubs) return clubs + " · " + row.sample.start_date;
  const side = row.group?.presence;
  if (
    result &&
    teammateSplit(result.request) &&
    (side === "with" || side === "without")
  ) {
    const teammate = namesFor(
      [result.request.split_by_player!],
      "players",
      result.identities,
    );
    return (side === "with" ? "With " : "Without ") + teammate;
  }
  const label = row.label;
  const month = row.group?.month;
  if (typeof month === "string" && label?.endsWith(month))
    return label.slice(0, -month.length) + timeLabel("month", month);
  if (
    row.group?.game &&
    label?.endsWith(String(row.group.game)) &&
    row.sample.performances === 1 &&
    row.sample.start_date &&
    row.sample.start_date === row.sample.end_date
  )
    return (
      label.slice(0, -String(row.group.game).length) + row.sample.start_date
    );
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
          groupIdentity(row, r),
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
  if (column === "name") return groupIdentity(item, result);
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
  if (!canBrowseGroups(data) || !isComplete(data)) return data;
  if ("view" in data) {
    const [s] = data.request.stages;
    const ids = s?.kind === "games" && s.opposed ? s.player_ids : undefined;
    if (
      ids?.length === 2 &&
      ids[0] !== ids[1] &&
      s.kind === "games" &&
      !s.rank &&
      s.by?.join() === "player" &&
      data.request.stages.length === 1 &&
      !data.order_by &&
      !data.support &&
      data.drill == null &&
      data.rows.length === 2 &&
      data.rows[0].keys.player === ids[1] &&
      data.rows[1].keys.player === ids[0]
    )
      return { ...data, rows: data.rows.toReversed() };
    return data;
  }
  const time = chronology(data);
  if (!sort) {
    if (
      data.request.split_difference &&
      data.complete &&
      data.drill == null &&
      data.rows.length === 2 &&
      data.rows[1].group?.presence === firstOperand(data.request) &&
      data.rows[0].group?.presence ===
        (firstOperand(data.request) === "with" ? "without" : "with")
    ) {
      const [a, b] = data.rows;
      return {
        ...data,
        display_order: splitPhrase(data.request),
        differences: differencesInOrder(data, b),
        rows: [
          { ...b, drill_index: b.drill_index ?? 1 },
          { ...a, drill_index: a.drill_index ?? 0 },
        ],
      };
    }
    if (!time || time.points.every((p, i) => p.row === data.rows[i]))
      return data;
    const positions = new Map(
      data.rows.map((row, index) => [row, row.drill_index ?? index]),
    );
    return {
      ...data,
      display_order: time.key + " asc",
      rows: time.points.map(({ row }) => ({
        ...row,
        drill_index: positions.get(row),
      })),
    };
  }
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
    key:
      time && sort.column === "name"
        ? String(row.group?.[time.key])
        : value(data, row, sort.column),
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
    ...(data.differences && {
      differences: differencesInOrder(data, rows[0]?.row),
    }),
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
