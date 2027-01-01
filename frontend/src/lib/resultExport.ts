import { performance } from "./performance";
import { playerName, isFraction } from "./search";
import { gameValue, shotMetric } from "./gameOrder";
import { sourceCutoff, independentSource } from "./studyGames";
import { primaryMeasure } from "./statLines";
import { fileRow, type FileRow } from "./exportEvidence";
import { splitDifference } from "./splitDifference";
import { sourceLabel } from "./records";
import type { SearchResult, StudyResult, Support } from "../api/study";
import { attendanceFor, looseRateBound } from "./missedGames";
import { attendanceRange } from "./studyDisplay";
import { studyTitle, studyIdentities } from "./studies";
import type { Game, GameResult, Participant, ResultRow } from "../api/search";
import { byGame } from "./gameSeries";
import { displayUnit, placement, valueText } from "./resultDisplay";
import { describeRequest, shownLog } from "./search";

type Field = string | number | null;
type ReportRow = Record<string, Field>;

export function exportScope(result: SearchResult) {
  if ("view" in result)
    return (
      "Current page of " +
      result.view +
      (result.drill != null ? " supporting records" : " groups") +
      " from " +
      (result.offset + 1)
    );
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
        : byGame(result)
          ? "games"
          : "groups";
  if (!total)
    return (
      (result.complete === false ? "No confirmed " : "No qualifying ") + scope
    );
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

function status(certain?: boolean | null) {
  return certain == null ? null : certain ? "Confirmed" : "Uncertain";
}

// Keep the credited performance separate from the box totals of the
// whole sample. Only the same verified link as on the card may name it.
function performanceFields(p: ReturnType<typeof performance>): ReportRow {
  if (!p) return {};
  return {
    performance_game_id: p.game_id,
    performance_game_date: p.game_date,
    performance_season: p.season,
    performance_player_id: p.player_id ?? null,
    performance_player_name: p.player_name ?? null,
    performance_team_id: p.team_id,
    performance_team_abbr: p.team_abbr,
    performance_opponent_team_id: p.opponent_team_id,
    performance_opponent_team_abbr: p.opponent_team_abbr,
    performance_result: p.wl,
    ...(p.calculation && {
      performance_calculation: p.calculation,
      performance_metric: p.metric!,
      performance_value: p.value!,
      performance_index: p.index!,
      performance_matches: p.matches!,
    }),
  };
}

function evidenceFields(row: ResultRow, result: GameResult): ReportRow {
  const e = row.evidence;
  const { position, certain, tiesCertain } = placement(result, row);
  const cells: ReportRow = {};
  // The original export reserves this pair for a settled rank AND tie.
  // A known position alone is retained with its own explicit status below.
  if (certain && tiesCertain) {
    cells.rank = row.rank;
    cells.tied = row.tied;
  }
  if (!e) {
    // Legacy ranks on partial populations describe verified games only.
    if (result.request.rank && !certain && position != null) {
      cells.verified_position = position;
      cells.verified_tie_size = row.tied ?? null;
      cells.position_status = status(false);
      cells.tie_status = status(false);
    }
    return cells;
  }
  if (result.request.rank) {
    cells.position_status = status(e.position_complete);
    cells.tie_status = status(e.ties_complete);
    if (!certain || !tiesCertain) {
      cells.verified_position = position;
      cells.verified_tie_size = position == null ? null : e.verified_tied;
      if (e.rank_range)
        [cells.best_position, cells.worst_position] = e.rank_range;
    }
  }
  cells.sample_status = status(e.sample_complete);
  cells.eligibility_status = status(e.eligibility_complete);
  cells.membership_status = status(e.membership_complete);
  if (e.missing?.length) cells.missing_measures = e.missing.join(", ");
  for (const [key, bounds] of Object.entries(e.rate_ranges ?? {})) {
    bounds.forEach((range, i) => {
      if (!range) return;
      const part = key + (i ? "_denominator" : "_numerator");
      [cells[part + "_min"], cells[part + "_max"]] = range;
    });
  }
  if (e.uncertain_measures.length)
    cells.uncertain_measures = e.uncertain_measures.join(", ");
  for (const [measure, range] of Object.entries(e.value_ranges)) {
    if (range) [cells[measure + "_min"], cells[measure + "_max"]] = range;
  }
  return cells;
}

function fields(row: FileRow, result: GameResult): ReportRow {
  const lineup = result.request.basis === "lineup";
  // A requested measure can be explicitly null. Its verified subtotal
  // belongs in verified_* and must not replace the unknown value here.
  const count = (key: "wins" | "losses" | "games") =>
    row.evidence?.uncertain_measures.includes(key)
      ? null
      : row.values?.[key] === undefined
        ? (row.sample[key] ?? null)
        : row.values[key];
  return {
    ...row.values,
    ...Object.fromEntries(
      Object.entries(row.verified_only ?? {}).map(([k, v]) => [
        "verified_" + k,
        v,
      ]),
    ),
    ...(row.sample_definition && {
      sample_definition: JSON.stringify(row.sample_definition),
    }),
    ...Object.fromEntries(
      Object.entries(row.line ?? {}).map(([k, v]) => [
        isFraction(k) ? k + "_fraction" : k + "_per_game",
        v,
      ]),
    ),
    ...Object.fromEntries(
      Object.entries(row.rate_inputs ?? {}).flatMap(([key, [num, den]]) => [
        [key + "_numerator", num],
        [key + "_denominator", den],
      ]),
    ),
    ...(row.missing && { missing_measures: row.missing.join(", ") }),
    group: row.label ?? null,
    ...row.group,
    team_id: row.team_id ?? null,
    team:
      row.team_name ??
      (result.request.matchup?.kind === "frequency" && row.team_id
        ? (row.label ?? null)
        : null),
    team_abbrs: row.team_abbrs?.join(" · ") ?? null,
    player_id: row.player_id,
    player: row.player_name,
    venue: row.venue,
    ...performanceFields(performance(row, result.request)),
    ...evidenceFields(row, result),
    ...(row.sample_basis && { sample_basis: row.sample_basis }),
    performances: row.sample.performances,
    // A record's sortable value is a win fraction. The engine also
    // returns totals and averages for the request's separate box metric.
    ...(result.request.calculation === "record" &&
      !result.request.analysis && {
        calculation: result.request.calculation,
        value_basis: "wins / team_games",
        sample_metric: result.request.metric,
      }),
    total: row.sample.total,
    average: row.sample.average,
    numerator: row.sample.numerator ?? null,
    denominator: row.sample.denominator ?? null,
    ...(!lineup &&
      (result.request.matchup?.kind !== "frequency" ||
        result.request.group_by === "team") && {
        wins: count("wins"),
        losses: count("losses"),
        games: count("games"),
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

function teamRank(result: GameResult, id?: number | null): ReportRow {
  const member = result.matchup?.members?.find((m) => m.id === id);
  return member
    ? {
        league_rank: member.rank ?? null,
        league_wins: member.wins ?? null,
        league_losses: member.losses ?? null,
        qualifying_dates: member.days ?? null,
      }
    : {};
}
type PrimaryReadings = ReadonlyMap<
  ResultRow["sample"],
  { raw: number; text: string; logUnit?: string }
>;
// The aggregate describes the games, not the number of dated rows.
// Preserve the original game count and full-precision sample separately.
function logReading(
  result: GameResult,
  row: ResultRow,
  readings?: PrimaryReadings,
) {
  const reading = readings?.get(row.sample);
  if (
    result.request.calculation !== "games" ||
    !Array.isArray(row.value) ||
    !reading?.logUnit ||
    reading.raw !== row.sample.average
  )
    return;
  return {
    sample_metric: result.request.metric,
    sample_unit: reading.logUnit,
    displayed_average: reading.text,
  };
}
function exportedValue(
  result: GameResult,
  row: ResultRow,
  readings?: PrimaryReadings,
) {
  const key = primaryMeasure(result);
  if (key && row.evidence?.uncertain_measures.includes(key))
    return "No exact value";
  const reading = readings?.get(row.sample);
  if (
    reading &&
    reading.raw === row.value &&
    (row.answer_value === undefined || row.answer_value === reading.raw)
  )
    return reading.text;
  return valueText(result, row);
}
function gameFields({ stats, participants, ...game }: Game) {
  return { ...game, ...stats, ...playerFields(participants) };
}

type Series = ReturnType<typeof byGame>;
function exportRows(
  result: GameResult,
  series: Series,
  readings?: PrimaryReadings,
): ReportRow[] {
  const { rows, request } = result;
  const log = shownLog(result);
  if (!log || series) {
    return rows.map((row) => ({
      ...fields(row, result),
      ...(result.display_order && {
        display_order: result.display_order,
        drill_index: row.drill_index,
      }),
      ...teamRank(result, row.team_id),
      ...(result.matchup?.cells && {
        pair_records: JSON.stringify(
          result.matchup.cells.filter((c) => c.team === row.team_id),
        ),
      }),
      ...(row.game_ids.length && { game_ids: row.game_ids.join(" ") }),
      // Grouped game lists carry a nested box per row. Keep the original
      // count and box fields alongside the credit shown for this date.
      ...(series &&
        Array.isArray(row.value) && {
          ...gameFields(row.value[0]),
          group_answer: exportedValue(result, row),
        }),
      ...logReading(result, row, readings),
      displayed_value: series
        ? series.value(row)
        : exportedValue(result, row, readings),
      value: series
        ? (series.raw(row) ?? null)
        : Array.isArray(row.value)
          ? row.sample.performances
          : row.value,
    }));
  }
  const { group, games } = log;
  return games.map((game) => ({
    ...fields(group, result),
    ...logReading(result, group, readings),
    ...(result.display_order && { display_order: result.display_order }),
    ...teamRank(result, group.team_id),
    group_answer: exportedValue(result, group),
    ...gameFields(game),
    // Preserve the original stats and export the same per-game fraction
    // when only its source credits were present. Never edit JSON records.
    ...(shotMetric(request.metric) &&
      !Object.hasOwn(game.stats ?? {}, request.metric) && {
        [request.metric]: gameValue(game, request.metric) ?? null,
      }),
    metric: request.metric,
  }));
}

const signedNumber = /^[-+−](?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?%?$/;
// Quote cells for CSV and neutralize formula-style text in spreadsheet readers.
export function tabular(headings: string[], rows: string[][]) {
  return [headings, ...rows]
    .map((row) =>
      row
        .map((v) =>
          // A sign shown as "−" or "+" is still a number when pasted.
          signedNumber.test(v)
            ? v.replace("−", "-").replace(/[+,]/g, "")
            : csvCell(v.replace(/[\r\n\t]/g, " ")),
        )
        .join("\t"),
    )
    .join("\r\n");
}

function csvCell(value: Field): string {
  if (value == null) return "";
  if (typeof value === "number") return String(value);
  const formula = /^\s*[=+@-]/.test(value) && !signedNumber.test(value);
  const escaped = (formula ? "'" : "") + value;
  return '"' + escaped.replaceAll('"', '""') + '"';
}

export function report(
  result: SearchResult,
  format: "csv" | "txt" | "json",
  export_scope = exportScope(result),
  readings?: PrimaryReadings,
): string {
  if ("view" in result) return studyReport(result, format, export_scope);
  const direction = result.request.split_difference;
  const delta = direction && splitDifference(result);
  const requested = direction
    ? {
        difference_direction: direction,
        difference_measure: result.request.analysis?.measures[0] ?? "primary",
        difference_value: delta?.amount ?? null,
        difference_unit: delta?.rate
          ? "percentage points"
          : delta
            ? displayUnit(result)
            : null,
      }
    : undefined;
  const file = {
    ...result,
    rows: result.rows.map((row) => fileRow(result, row)),
  };
  const series = byGame(file, true);
  const unit = series?.label ?? displayUnit(result);
  if (format === "json")
    return JSON.stringify(
      {
        export_scope,
        display_unit: unit,
        ...requested,
        result: file,
      },
      null,
      2,
    );
  const context = {
    export_scope,
    ...(result.definition_version && {
      definition_version: result.definition_version,
      qualified_groups: result.qualified_group_count ?? result.group_count,
    }),
    resolved_request: JSON.stringify(result.request),
    ...requested,
    ...(result.comparison && {
      difference_first_id: result.comparison.first,
      difference_second_id: result.comparison.second,
      ...Object.fromEntries(
        Object.entries(result.comparison.differences).map(([key, value]) => [
          "difference_" + key,
          value,
        ]),
      ),
      ...Object.fromEntries(
        Object.entries(result.comparison.relative).map(([key, value]) => [
          "relative_change_" + key,
          value,
        ]),
      ),
    }),
    ...(result.matchup && {
      eligible: result.matchup.eligible,
      unresolved: result.matchup.unresolved,
      finals: result.matchup.finals,
      tied_finals: result.matchup.ties ?? null,
      excluded_finals: result.matchup.excluded ?? null,
      matched_finals: result.matchup.successes ?? null,
    }),
    metric: result.request.metric,
    unit,
    ...(series && { source_unit: result.unit }),
    query: describeRequest(result.request, result.identities),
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
    ...(result.membership_complete != null && {
      display_coverage: status(result.display_complete),
      wider_population: result.population_note ?? null,
      result_membership: status(result.membership_complete),
      result_ranking: status(result.rank_complete),
      additional_possible_groups: result.additional_possible_groups ?? null,
      possible_entrants: result.possible_entrants?.join(" · ") ?? null,
    }),
    excluded: result.excluded ?? 0,
    notes: result.notes.join(" · "),
  };
  const rows = exportRows(file, series, readings);
  if (format === "txt")
    return [
      context.query,
      requested &&
        (requested.difference_value == null
          ? "Difference unavailable in this selection"
          : "Requested difference " +
            requested.difference_value +
            " " +
            requested.difference_unit),
      ...(context.definition_version
        ? [
            "Definitions v" +
              context.definition_version +
              " · " +
              context.qualified_groups +
              (context.qualified_groups === 1
                ? " qualifying group"
                : " qualifying groups"),
          ]
        : []),
      "Resolved request " + context.resolved_request,
      export_scope,
      "Source through " + result.cutoff + " · " + result.generation,
      (result.display_complete && !result.complete
        ? "Displayed rows confirmed · Wider population partial"
        : context.coverage) +
        " · Excluded " +
        context.excluded,
      result.population_note,
      context.result_membership &&
        "Result membership " + context.result_membership,
      context.result_ranking && "Result ranking " + context.result_ranking,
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
    ? rows.map((row, i) => {
        const sample = file.rows[i];
        // A companion row comes from a different request on the same
        // generation. Inline answers have no post-selection floors.
        return {
          ...row,
          ...context,
          ...(sample?.sample_definition && {
            matched_performances: sample.sample.performances,
            qualified_performances: sample.sample.performances,
          }),
        };
      })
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

function supportingFields(result: StudyResult, record: Support): ReportRow {
  const stage = result.request.stages.find((s) => s.name === record.stage);
  const g = record.game;
  if (!g || stage?.kind !== "games") return {};
  const flat: ReportRow = {
    record_type: sourceLabel(stage, (id) => playerName(result.identities, id)),
    game_date: g.game_date,
    team: g.team_abbr,
    team_id: g.team_id,
    opponent: g.opponent_team_abbr,
    opponent_id: g.opponent_team_id,
    venue: g.venue,
    final_outcome: g.wl,
    player_id: g.player_id ?? null,
    player: g.player_name ?? null,
  };
  for (const [prefix, values] of [
    ["stats", g.stats],
    ["action", record.action],
    ["context", record.context],
  ] as const) {
    for (const [key, value] of Object.entries(values ?? {})) {
      flat[prefix + "." + key] =
        typeof value === "boolean" ? Number(value) : value;
    }
  }
  return flat;
}

function studyReport(
  result: StudyResult,
  format: "csv" | "json" | "txt",
  export_scope: string,
) {
  const attendance = attendanceFor(result);
  const range = attendanceRange(result);
  const coverage_note = range
    ? `Possible missed-game rate ${range}. No missed-game rate is confirmed while roster dates or appearances remain unresolved.`
    : attendance &&
        result.rows.some((row) =>
          looseRateBound(row.evidence.value_ranges[attendance.rate]),
        )
      ? "Roster dates remain unresolved. The raw bounds for " +
        attendance.rate +
        " use independent game counts and may exceed 100%. No missed-game rate is confirmed."
      : undefined;
  const through = sourceCutoff(result);
  const stage = independentSource(result.request, result.view);
  if (format === "json")
    return JSON.stringify(
      {
        export_scope,
        coverage_note,
        ...(through !== result.cutoff && { through }),
        result,
      },
      null,
      2,
    );
  const context = {
    export_scope,
    ...(coverage_note && { coverage_note }),
    resolved_request: JSON.stringify(result.request),
    generation: result.generation,
    through,
    ...(through !== result.cutoff && { study_cutoff: result.cutoff }),
    definition_version: result.definition_version,
    scope: studyTitle(
      stage && result.request.stages.length > 1
        ? { version: result.request.version, stages: [stage] }
        : result.request,
      studyIdentities(result),
    ),
    ...(result.order_by
      ? {
          display_order:
            result.order_by.replace(/^-/, "") +
            (result.order_by.startsWith("-") ? " desc" : " asc"),
        }
      : {}),
    coverage: result.complete ? "Complete" : "Partial",
    stages: JSON.stringify(result.stages),
    columns: JSON.stringify(result.columns),
    notes: result.notes.join(" · "),
    unmatched: JSON.stringify(result.unmatched),
    possible_entrants: JSON.stringify(result.possible_entrants),
    ...(result.entrants_without_value && {
      entrants_without_value: result.entrants_without_value,
      ...(result.entrants_missing_minutes && {
        entrants_missing_minutes: result.entrants_missing_minutes,
      }),
    }),
    withheld: JSON.stringify(result.withheld ?? []),
    support_scope: result.support?.scope ?? null,
  };
  const records: ReportRow[] = result.rows.map((row) => ({
    ...context,
    ...Object.fromEntries(
      Object.entries(row.keys).map(([k, v]) => ["key." + k, v]),
    ),
    labels: JSON.stringify(row.labels),
    ...performanceFields(performance(row, stage)),
    ...Object.fromEntries(
      Object.entries(row.values).map(([k, v]) => ["value." + k, v]),
    ),
    rank: row.rank,
    tied: row.tied,
    verified_position: row.evidence.verified_rank,
    ...(row.evidence.rank_range && {
      best_position: row.evidence.rank_range[0],
      worst_position: row.evidence.rank_range[1],
    }),
    ...Object.fromEntries(
      Object.entries(row.evidence.value_ranges).flatMap(([key, range]) => [
        ["minimum." + key, range[0]],
        ["maximum." + key, range[1]],
      ]),
    ),
    evidence: JSON.stringify(row.evidence),
    missing: row.missing.join(", "),
    denominators: JSON.stringify(row.rate_inputs),
    context: JSON.stringify(row.context),
  }));
  if (!records.length) records.push(context);
  const data = result.support?.records.length
    ? result.support.records.map((record) => ({
        ...records[0],
        source: record.stage,
        game_id: record.game?.game_id ?? null,
        ...supportingFields(result, record),
        record: JSON.stringify(record),
        supporting_groups: JSON.stringify(result.support!.links),
      }))
    : records;
  const keys = [...new Set(data.flatMap((row) => Object.keys(row)))];
  if (format === "txt")
    return data
      .map((row) =>
        Object.entries(row)
          .filter(([, v]) => v != null)
          .map(([k, v]) => k + " " + v)
          .join("\n"),
      )
      .join("\n\n");
  return [keys, ...data.map((row: ReportRow) => keys.map((key) => row[key]))]
    .map((line) => line.map(csvCell).join(","))
    .join("\r\n");
}
