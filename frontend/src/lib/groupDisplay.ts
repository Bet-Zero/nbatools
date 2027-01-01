import { historicalTeam } from "./studyTeams";
import { groupSubject, plural } from "./resultDisplay";
import { shortDate, dateSpan, seasonStart } from "./displayDates";
import type { ColumnId, GameResult, ResultRow } from "../api/search";
import type { SearchResult, StudyRow } from "../api/study";
import { name } from "./studyDisplay";
import { fileRow } from "./exportEvidence";
import { countData, isComplete } from "./collection";
import {
  playerName,
  groups,
  sampleKeys,
  shownLog,
  splitPhrase,
} from "./search";
import { differencesInOrder, firstOperand } from "./splitDifference";
import { combinedClubs, orderedGames } from "./gameOrder";
import { byGame, latestGames, studySeries } from "./gameSeries";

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

// Excerpt the ordered card only. Leave the calendar, charts, and table
// intact, so omitted rows never become reported holes in the data.
export function periodExcerpt<T>(
  points: T[],
  period: string | undefined,
  minimal: boolean,
) {
  if (!period || points.length <= (minimal ? 4 : 7)) return;
  const recent = period === "season" && !minimal;
  return {
    shown: [points[0], ...points.slice(recent ? -3 : -1)],
    detail:
      (recent ? "First and latest 3 of " : "First and last of ") +
      plural(points.length, period),
  };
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
  if (ids.size !== 1) return;
  const points = periodsInOrder(key, r.rows, (x) => x.group?.[key]);
  return points && { key, points };
}

export function periodsInOrder<Row>(
  key: "month" | "season",
  rows: Row[],
  value: (x: Row) => unknown,
) {
  const names = rows.map((x) => String(value(x) ?? ""));
  if (
    new Set(names).size !== names.length ||
    !names.every((s) =>
      key === "month"
        ? /^\d{4}-(0[1-9]|1[0-2])$/.test(s)
        : /^\d{4}-\d{2}$/.test(s),
    )
  )
    return;
  const points = rows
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
  return points;
}

type Series = NonNullable<ReturnType<typeof chronology>>;

// A month without a row can also mean a failed qualification. Account
// for the entire single-subject sample before calling it an empty month.
function coveredMonths(r: GameResult, points: Series["points"]) {
  const q = r.request;
  const subject = q.subject ?? "player";
  const ids = subject === "team" ? q.team_ids : q.player_ids;
  if (
    ids?.length !== 1 ||
    (q.end_season && q.end_season !== q.season) ||
    !r.complete ||
    r.display_complete === false ||
    r.membership_complete === false ||
    r.excluded ||
    r.context_only ||
    q.limit ||
    q.game_ids?.length ||
    q.min_attempts ||
    q.minimum !== 1 ||
    q.period ||
    q.court_minutes ||
    q.analysis?.having.length ||
    q.analysis?.minimums.length ||
    (q.basis && q.basis !== "game") ||
    q.steps.some((s) => "last" in s) ||
    r.matched.performances !== r.qualified.performances
  )
    return;
  const games = new Set<string>();
  for (const { row } of points) {
    if (
      (subject === "team" ? row.team_id : row.player_id) !== ids[0] ||
      !row.game_ids.length ||
      row.game_ids.length !== row.sample.performances ||
      row.sample.start_date?.slice(0, 7) !== row.group?.month ||
      row.sample.end_date?.slice(0, 7) !== row.group?.month
    )
      return;
    for (const id of row.game_ids) games.add(id);
  }
  if (games.size !== r.matched.performances) return;
  // There is no general season opening date on the response. Only extend
  // before the first matching game when the question supplies that bound.
  return calendarBounds(q, r.cutoff, points);
}

type CalendarPoint = { order: number };
export function calendarBounds(
  q: Pick<GameResult["request"], "start_date" | "end_date" | "season">,
  cutoff: string,
  points: CalendarPoint[],
) {
  const month = (date: string) => {
    if (!/^\d{4}-(0[1-9]|1[0-2])-\d{2}$/.test(date)) return;
    return Number(date.slice(0, 4)) * 12 + Number(date.slice(5, 7));
  };
  const july = Number(q.season.slice(0, 4)) * 12 + 7;
  const first = q.start_date ? month(q.start_date) : points[0].order;
  const end = month(q.end_date && q.end_date < cutoff ? q.end_date : cutoff);
  if (
    !first ||
    !end ||
    first < july ||
    end >= july + 12 ||
    first > points[0].order ||
    end < points.at(-1)!.order
  )
    return;
  return { first, end };
}

// Gap notes never become rows, drills, games or zero values. Keep a
// missing result distinct from no games matching the resolved request.
export function calendarGaps(r: GameResult, { key, points }: Series) {
  const covered = key === "month" ? coveredMonths(r, points) : undefined;
  return missingPeriods(
    key,
    points,
    covered,
    noGamesLabel(r.request, !!r.request.analysis),
    r.complete && r.membership_complete !== false && !r.request.limit
      ? r.request
      : undefined,
  );
}

export function noGamesLabel(
  q: Pick<
    GameResult["request"],
    | "subject"
    | "team_ids"
    | "opponent_ids"
    | "start_date"
    | "end_date"
    | "steps"
  >,
  restricted: boolean,
) {
  const [step] = q.steps;
  // Only unconditional samples (or venue alone) establish a lack of
  // appearances. A loss or points filter could exclude a game played.
  const player =
    q.subject !== "team" &&
    !q.team_ids?.length &&
    !q.opponent_ids?.length &&
    !q.start_date &&
    !q.end_date &&
    !restricted;
  const gapLabel =
    player && !q.steps.length
      ? "No appearances"
      : player &&
          q.steps.length === 1 &&
          "venue" in step &&
          step.venue !== "neutral"
        ? "No " + (step.venue === "away" ? "road" : "home") + " appearances"
        : "No matching games";
  return gapLabel;
}

export function missingPeriods(
  key: "month" | "season",
  points: CalendarPoint[],
  covered: ReturnType<typeof calendarBounds>,
  gapLabel: string,
  scope?: Pick<
    GameResult["request"],
    "season" | "end_season" | "start_date" | "end_date"
  >,
) {
  // A requested season span establishes the boundaries of a complete
  // result, never the absence of games. A date-clipped request may
  // intentionally skip an endpoint season. Leave its outer bounds alone.
  const first =
    key === "season" && scope?.end_season && !scope.start_date
      ? seasonStart(scope.season)
      : undefined;
  const last =
    key === "season" && scope?.end_season && !scope.end_date
      ? seasonStart(scope.end_season)
      : undefined;
  const span =
    points.length &&
    first &&
    last &&
    first <= points[0].order &&
    last >= points.at(-1)!.order
      ? { first, end: last }
      : undefined;
  const edges = covered ?? span;
  const label = (order: number) => {
    if (key === "season") return order + "–" + String(order + 1).slice(-2);
    const month = new Date(
      Date.UTC(Math.floor((order - 1) / 12), (order - 1) % 12),
    );
    return monthName.format(month);
  };
  const notes = new Map<number, string>();
  let count = 0;
  for (let i = 0; i <= points.length; i++) {
    const from = i ? points[i - 1].order + 1 : edges?.first;
    const to = i < points.length ? points[i].order - 1 : edges?.end;
    if (from == null || to == null) continue;
    if (to < from) continue;
    notes.set(
      i,
      from === to ? label(from) : label(from) + " through " + label(to),
    );
    count += to - from + 1;
  }
  const periods = new Intl.ListFormat("en").format(notes.values());
  if (covered && count) {
    return { gaps: notes, gapLabel, detail: gapLabel + " in " + periods };
  }
  return {
    detail: !count
      ? ""
      : notes.size > (span ? 3 : 2)
        ? count +
          (span ? " requested " : " intervening ") +
          key +
          "s without results"
        : (count === 1 ? "No result for " : "No results for ") + periods,
  };
}

export function teammateSplit(q: GameResult["request"]) {
  const ids = q.subject === "team" ? q.team_ids : q.player_ids;
  return (
    !!q.split_by_player &&
    ids?.length === 1 &&
    groups(q).join() === (q.subject ?? "player")
  );
}

// Presence is a grouping key, never the last word in the backend label.
// A drill has no parent table beside it to establish the primary subject.
export function presenceLabel(row: ResultRow, r: GameResult) {
  const q = r.request;
  if (!teammateSplit(q)) return;
  const side = row.group?.presence;
  if (side !== "with" && side !== "without") return;
  const peer = playerName(r.identities, q.split_by_player);
  return (
    (side === "with" ? "With " : "Without ") + (peer || "the selected player")
  );
}

export function groupIdentity(row: ResultRow, result?: GameResult) {
  const clubs = combinedClubs(row, result);
  if (clubs) return clubs + " · " + row.sample.start_date;
  if (result && teammateSplit(result.request)) {
    const side = presenceLabel(row, result) ?? "Split unavailable";
    return result.drill != null
      ? [row.player_name || row.team_name, side].filter(Boolean).join(" · ")
      : side;
  }
  const who = groupSubject(row);
  if (
    who &&
    row.team_id &&
    result?.request.subject === "team" &&
    !row.group?.game
  ) {
    const label = historicalTeam(
      row.team_id,
      result.request,
      row.club ? [row.club] : result.sample_clubs,
    );
    if (label) return label;
  }
  if (who) {
    if (!row.group?.game) return who;
    const s = row.sample;
    if (s.performances === 1 && s.start_date && s.start_date === s.end_date)
      return who + " · " + s.start_date;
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

export function groupNames(r: SearchResult, plan?: TableOrder) {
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
    ? r.rows.map((row) =>
        [
          plan?.label?.(row),
          name(row),
          typeof row.values.first_date === "string"
            ? shortDate(row.values.first_date)
            : "",
        ].join(" "),
      )
    : r.rows.map((row) =>
        [
          plan?.label?.(row),
          groupIdentity(row, r),
          r.request.sequence === "runs" &&
            dateSpan(row.sample.start_date, row.sample.end_date),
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
  if (
    column === "name" &&
    result.request.sequence === "runs" &&
    item.group?.run
  )
    return item.sample.start_date;
  if (column === "name") return groupIdentity(item, result);
  // A possible value or a verified-only count isn't an exact sort key.
  // Keep these rows, in their original order, after known values.
  const row = fileRow(result, item);
  const e = row.evidence;
  const sample = row.sample;
  switch (column) {
    case "sample_average":
      return result.request.calculation === "games" &&
        Array.isArray(row.value) &&
        e?.sample_complete !== false &&
        !e?.uncertain_measures.length
        ? sample.average
        : null;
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

// Order a whole, unranked field of named subjects. Leave duplicates,
// partial pages, and any explicitly sorted results alone.
export function subjectOrder<T>(
  rows: T[],
  ids: number[],
  id: (row: T) => number | null | undefined,
) {
  if (
    ids.length !== rows.length ||
    ids.length < 2 ||
    new Set(ids).size !== ids.length
  )
    return rows;
  const index = new Map(rows.map((row) => [id(row), row]));
  if (index.size !== rows.length || ids.some((key) => !index.has(key)))
    return rows;
  const next = ids.map((key) => index.get(key)!);
  return next.every((row, i) => rows[i] === row) ? rows : next;
}

// Bind the checked dates to one response, including when it is *not*
// a game series. A new page or refreshed result must bind its own rows.
export function tableOrder(
  source: SearchResult,
  cells?: number[],
  label?: (row: ResultRow | StudyRow) => string | undefined,
) {
  return "view" in source
    ? { source, cells, label, study: studySeries(source) }
    : { source, cells, label, game: byGame(source) };
}
export type TableOrder = ReturnType<typeof tableOrder>;

function initialRows<T extends { drill_index?: number | null }>(
  rows: T[],
  ids: number[],
) {
  const indexed = rows.map((row, i) => ({
    ...row,
    drill_index: row.drill_index ?? i,
  }));
  const ordered = subjectOrder(indexed, ids, (x) => x.drill_index);
  return ordered === indexed ? rows : ordered;
}

/** Presentation only. Never feed a sort, page, or name match back into
 * qualification. Every row retains its original drill locator and rank. */
export function orderedGroups(
  data: SearchResult,
  sort?: GroupSort,
  planned?: TableOrder,
): SearchResult {
  if (!canBrowseGroups(data) || !isComplete(data)) return data;
  const order = planned?.source === data ? planned : tableOrder(data);
  if (!sort && order.cells && data.drill == null) {
    // Crossed samples do not have an inherent wire order. Start with the
    // same cells as the card, never displacing an explicit table order.
    if ("view" in data) {
      if (!data.order_by)
        return { ...data, rows: initialRows(data.rows, order.cells) };
    } else if (!data.display_order) {
      const rows = initialRows(data.rows, order.cells);
      return {
        ...data,
        rows,
        ...(data.differences && {
          differences: differencesInOrder(data, rows[0]),
        }),
      };
    }
  }
  if ("view" in data) {
    const [s] = data.request.stages;
    if (
      s?.kind === "games" &&
      !s.rank &&
      data.request.stages.length === 1 &&
      !data.order_by &&
      !data.support &&
      data.drill == null &&
      !sort
    ) {
      const subject = s.subject ?? "player";
      const ids = subject === "player" ? s.player_ids : s.team_ids;
      const by = sampleKeys(s);
      const dims = by.filter((k) => k !== subject);
      const key = dims[0];
      if (
        ids?.length === 1 &&
        dims.length === 1 &&
        (key === "season" || key === "month") &&
        data.rows.every((row) => row.keys[subject] === ids[0])
      ) {
        const points = periodsInOrder(
          key,
          data.rows.map((row, i) => ({
            ...row,
            drill_index: row.drill_index ?? i,
          })),
          (x) => x.keys[key],
        );
        if (points) return { ...data, rows: points.map((x) => x.row) };
      }
      const series = order.study;
      if (series) {
        const direction = series.clock?.mode === "first" ? 1 : -1;
        const rows = data.rows
          .map((row, i) => ({ ...row, drill_index: row.drill_index ?? i }))
          .sort(
            (x, y) =>
              direction *
              String(x.values.first_date).localeCompare(
                String(y.values.first_date),
              ),
          );
        return { ...data, rows };
      }
      if (
        ids?.length &&
        by.length === 1 &&
        by[0] === subject &&
        (s.by?.length || data.stages?.[0]?.keys?.join() === subject)
      ) {
        const rows = subjectOrder(data.rows, ids, (row) =>
          Number(row.keys[subject]),
        );
        if (rows !== data.rows) return { ...data, rows };
      }
    }
    return data;
  }
  const time = chronology(data);
  const series = order.game;
  if (series && !sort) sort = latestGames;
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
        : series && sort.column === "name"
          ? row.sample.start_date
          : series && sort.column === "value"
            ? series.raw(row)
            : sort.column === "name"
              ? (order.label?.(row) ?? value(data, row, sort.column))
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
