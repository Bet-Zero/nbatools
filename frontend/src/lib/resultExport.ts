import type { GameResult, Participant, ResultRow } from "../api/search";
import { displayUnit, valueText } from "./resultDisplay";
import { describeRequest, shownLog } from "./search";

type Field = string | number | null;
type ReportRow = Record<string, Field>;

export function exportScope(result: GameResult) {
  if (result.context_only) return "Context only · no verified roster dates";
  const { rows, offset, has_more, group_count } = result;
  const log = shownLog(result)?.games;
  const count = log ? log.length : rows.length;
  const total = log ? rows[0].sample.performances : group_count;
  const scope =
    result.request.basis === "lineup"
      ? "lineups"
      : log
        ? result.request.period && result.request.period !== "OT"
          ? "periods"
          : "games"
        : "groups";
  if (!total) return "No qualifying " + scope;
  if (!offset && !has_more && count === total)
    return total === 1
      ? "1 " + scope.slice(0, -1)
      : "All " + total + " " + scope;
  return (
    "Only " +
    scope +
    " " +
    (offset + 1) +
    "–" +
    (offset + count) +
    " of " +
    total
  );
}

function fields(row: ResultRow, result: GameResult): ReportRow {
  const lineup = result.request.basis === "lineup";
  return {
    group: row.label ?? null,
    ...row.group,
    team_id: row.team_id ?? null,
    team: row.team_name ?? null,
    team_abbrs: row.team_abbrs?.join(" · ") ?? null,
    player_id: row.player_id,
    player: row.player_name,
    venue: row.venue,
    ...(result.complete !== false && { rank: row.rank, tied: row.tied }),
    performances: row.sample.performances,
    total: row.sample.total,
    average: row.sample.average,
    numerator: row.sample.numerator ?? null,
    denominator: row.sample.denominator ?? null,
    ...(!lineup && {
      wins: row.sample.wins ?? null,
      losses: row.sample.losses ?? null,
      games: row.sample.games ?? null,
      team_games: row.sample.team_games ?? null,
    }),
    players: row.sample.players,
    ...(!lineup && {
      first_game: row.sample.start_date,
      last_game: row.sample.end_date,
    }),
    ...Object.fromEntries(
      Object.entries(row.sample.totals ?? {}).map(([key, value]) => [
        "sample_" + key,
        value,
      ]),
    ),
  };
}

function playerFields(players: Participant[] = []) {
  const cells: ReportRow = {};
  for (const player of players) {
    // One player can be absent on the requested team and play for its opponent.
    const prefix = player.side + "_" + player.player_id + "_";
    cells[prefix + "name"] = player.player_name;
    cells[prefix + "participation"] = player.participation;
    cells[prefix + "appearance_team"] = player.appearance_team_abbr ?? null;
    for (const [stat, value] of Object.entries(player.stats))
      cells[prefix + stat] = value;
  }
  return cells;
}

function exportRows(result: GameResult): ReportRow[] {
  const { rows, request } = result;
  const log = shownLog(result);
  if (!log) {
    return rows.map((row) => ({
      ...fields(row, result),
      displayed_value: valueText(result, row),
      value: Array.isArray(row.value) ? row.sample.performances : row.value,
    }));
  }
  const { group, games } = log;
  return games.map(({ stats, participants, ...game }) => ({
    ...fields(group, result),
    group_answer: valueText(result, group),
    ...game,
    ...stats,
    ...playerFields(participants),
    metric: request.metric,
  }));
}

// Quote cells for CSV and neutralize formula-style text in spreadsheet readers.
function csvCell(value: Field): string {
  if (value == null) return "";
  if (typeof value === "number") return String(value);
  const escaped = (/^\s*[=+@-]/.test(value) ? "'" : "") + value;
  return '"' + escaped.replaceAll('"', '""') + '"';
}

export function report(
  result: GameResult,
  format: "csv" | "txt" | "json",
): string {
  const export_scope = exportScope(result);
  if (format === "json")
    return JSON.stringify(
      { export_scope, display_unit: displayUnit(result), result },
      null,
      2,
    );
  const context = {
    export_scope,
    metric: result.request.metric,
    unit: displayUnit(result),
    query: describeRequest(result.request),
    matched_performances: result.matched.performances,
    qualified_performances: result.qualified.performances,
    through: result.cutoff,
    generation: result.generation,
    period:
      result.request.period ??
      (!result.request.basis || result.request.basis === "game"
        ? "Full game"
        : null),
    source: result.request.basis ?? "game",
    coverage: result.complete === false ? "Partial" : "Complete",
    excluded: result.excluded ?? 0,
    notes: result.notes.join(" · "),
  };
  const rows = exportRows(result);
  if (format === "txt")
    return [
      context.query,
      export_scope,
      "Source through " + result.cutoff + " · " + result.generation,
      context.coverage + " · Excluded " + context.excluded,
      context.notes,
      ...rows.map((row) =>
        Object.entries(row)
          .filter(([, value]) => value != null)
          .map(
            ([key, value]) =>
              (key === "displayed_value"
                ? context.unit
                : key.replaceAll("_", " ")) +
              " " +
              value,
          )
          .join(" · "),
      ),
    ]
      .filter(Boolean)
      .join("\n");
  const records: ReportRow[] = rows.length
    ? rows.map((row) => ({ ...row, ...context }))
    : [context];
  const keys = [...new Set(records.flatMap((row) => Object.keys(row)))];
  return [keys, ...records.map((row) => keys.map((key) => row[key]))]
    .map((line) => line.map(csvCell).join(","))
    .join("\r\n");
}

export function download(content: string, filename: string, type: string) {
  const objectUrl = URL.createObjectURL(
    new Blob([content], { type: type + ";charset=utf-8" }),
  );
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}
