import type { ResultMetadata } from "../api/types";
import { formatColHeader } from "./tableFormatting";

export function qualifiedSnapshotCutoff(metadata?: ResultMetadata | null): string | undefined {
  const scope = metadata?.data_scope;
  return scope?.kind === "qualified_snapshot" && /^\d{4}-\d{2}-\d{2}$/.test(scope.through)
    ? scope.through
    : undefined;
}

/** Executed empty samples can show applied scope; refusals cannot. */
export function hasQualifiedEmptyContext(
  reason: string | null | undefined,
  status: string,
  metadata: ResultMetadata | null | undefined,
): boolean {
  if (status !== "no_result" || reason !== "no_match") return false;
  const blocked = metadata?.unsupported_filters;
  if (Array.isArray(blocked) ? blocked.length > 0 : Boolean(blocked)) return false;
  return Array.isArray(metadata?.applied_filters) && metadata.applied_filters.some(
    (filter) => typeof filter?.label === "string" && filter.label.trim().length > 0
      && typeof filter?.value === "string" && filter.value.trim().length > 0,
  );
}

export interface NoResultDetail {
  kind: "Note" | "Caveat";
  text: string;
}

export interface NoResultGuidance {
  querySuggestions: string[];
  nextSteps: string[];
}

const NO_DATA_STEPS = [
  "Try a season covered by this snapshot",
  "Broaden the date window",
  "Remove narrow split filters",
];

const GENERIC_NO_MATCH_STEPS = [
  "Try a different season or date range",
  "Broaden stat filters or split filters",
  "Remove narrow split filters",
];

const MONTH_LABELS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export function buildNoResultDetails(
  notes: string[] = [],
  caveats: string[] = [],
  metadata?: ResultMetadata | null,
): NoResultDetail[] {
  const keep = (text: string): boolean => !/^unsupported_boundary:/i.test(text.trim());
  return uniqueDetails([
    ...productFacingNotices(notes.filter(keep)).map((text) => ({
      kind: "Note" as const,
      text,
    })),
    ...productFacingNotices(caveats.filter(keep)).map((text) => ({
      kind: "Caveat" as const,
      text,
    })),
    ...productFacingNotices(metadataNotes(metadata?.notes).filter(keep)).map(
      (text) => ({
        kind: "Note" as const,
        text,
      }),
    ),
  ]);
}

export function productFacingNotice(text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed) return null;

  if (/^sample_advanced_metrics:/i.test(trimmed)) {
    return "Advanced rate stats were recalculated using only this filtered sample.";
  }

  if (/^season_high:/i.test(trimmed)) {
    return "Showing league-wide single-game scoring performances.";
  }

  if (/^multi-player availability filters are not supported/i.test(trimmed)) {
    return "The requested participation conditions could not be verified for this sample.";
  }

  if (/^unsupported_boundary: (multi-player availability|requested availability player)/i.test(trimmed)) {
    return "The requested participation conditions could not be verified for this sample.";
  }

  if (/^bare player-vs-player queries are ambiguous/i.test(trimmed)) {
    return "Bare player-vs-player queries need a comparison, head-to-head, or stats-vs scope.";
  }

  if (
    /^default:\s*player streak uses three-season window when no season specified$/i.test(
      trimmed,
    )
  ) {
    return "Because no season was specified, this search used the last three seasons.";
  }

  if (/^default:\s*<metric> only/i.test(trimmed)) return null;
  if (/^leaderboard_source:/i.test(trimmed)) return null;

  if (/\b(?:leaderboard|compound_event)_[a-z_]+\b/i.test(trimmed)) return null;
  return trimmed;
}

export function productFacingNotices(texts: string[]): string[] {
  return texts
    .map((text) => productFacingNotice(text))
    .filter((text): text is string => text !== null);
}

export function buildNoResultGuidance(
  reason: string | null | undefined,
  status: string,
  metadata?: ResultMetadata | null,
): NoResultGuidance {
  const backendQueries = suggestedQueryLines(metadata);
  if (backendQueries.length > 0) {
    return { querySuggestions: backendQueries, nextSteps: [] };
  }

  if (status === "error" || reason === "error" || reason === "unrouted") {
    return { querySuggestions: [], nextSteps: [] };
  }

  if (reason === "no_data") {
    return { querySuggestions: [], nextSteps: NO_DATA_STEPS };
  }

  if (reason === "no_match" || !reason) {
    return { querySuggestions: [], nextSteps: GENERIC_NO_MATCH_STEPS };
  }

  return { querySuggestions: [], nextSteps: [] };
}

export function readableNoResultMessage(
  fallback: string,
  reason: string | null | undefined,
  metadata: ResultMetadata | null | undefined,
  detailTexts: string[],
): string {
  if ((reason === "unsupported" || reason === "filter_not_supported") && hasUnverifiedParticipation(metadata, detailTexts)) {
    const season = typeof metadata?.season === "string" ? ` Requested season: ${metadata.season}.` : "";
    return `The requested player participation conditions could not be verified for this sample. Missing records establish neither a missed game nor nonmembership.${season}`;
  }

  if (unsupportedFilters(metadata).includes("availability_status")) {
    return "The requested filter or metric is not available in the current dataset.";
  }

  if (isBarePlayerVsPlayerAmbiguity(reason, metadata)) {
    return "This could mean a few different things. Try a more specific query, such as a season comparison or stats-vs phrasing.";
  }

  if (reason === "no_data") {
    const subject = metadata?.player_context?.player_name ?? metadata?.team_context?.team_name ?? metadata?.player ?? metadata?.team;
    const season = metadata?.season;
    const start = typeof metadata?.start_date === "string" ? metadata.start_date.trim() : "";
    const end = typeof metadata?.end_date === "string" ? metadata.end_date.trim() : "";
    if (start || end) {
      const owner = typeof subject === "string" && subject.trim() ? ` for ${subject}` : "";
      let window: string;
      if (start && end) {
        window = start === end ? `on ${start}` : `from ${start} through ${end}`;
      } else {
        window = start ? `from ${start} onward` : `through ${end}`;
      }
      return `Data is unavailable${owner} ${window}.`;
    }
    if (typeof subject === "string" && subject.trim() && typeof season === "string" && season.trim()) {
      return `Data is not available for ${subject} in ${season}.`;
    }
  }

  if (reason === "no_match" && (metadata?.with_player || metadata?.without_player)) {
    if (metadata?.participation_scope === "team") {
      return "No selected games matched this team-appearance condition. Before joining and after leaving are included; opponent appearances do not count as appearances for the selected team.";
    }
    if (metadata?.participation_scope === "game") {
      return "No selected games matched this game-wide appearance condition. This checks appearances anywhere in each game, for either team.";
    }
    if (metadata?.participation_scope === "opponent") {
      return "No selected games matched this opponent-appearance condition. Only appearances for the opposing team count.";
    }
    const scope = noResultDateRange(metadata);
    const season = typeof metadata?.season === "string" ? ` Requested season: ${metadata.season}.` : "";
    return `No eligible games matched all requested conditions${scope ? ` for ${scope}` : ""}. Verified nonmembers are excluded from participation samples.${season}`;
  }

  if (isDateNoMatch(reason, metadata)) {
    const dateRange = noResultDateRange(metadata);
    if (dateRange) return `No NBA games matched ${dateRange}.`;
  }

  const columnMessage =
    columnUnavailableMessage(reason) ??
    detailTexts
      .map((text) => columnUnavailableMessage(text))
      .find(Boolean);
  if (columnMessage) return columnMessage;

  const unsupportedStatMessage =
    unsupportedStatCopy(reason) ??
    detailTexts
      .map((text) => unsupportedStatCopy(text))
      .find(Boolean);
  if (unsupportedStatMessage) return unsupportedStatMessage;

  if (reason === "filter_not_supported") {
    if (unsupportedFilters(metadata).includes("other_team_stat")) {
      return "A condition on another named team's statistics is not supported for this sample yet.";
    }
    const metric = metricFromMetadata(metadata);
    if (metric) {
      return `${metricLabel(metric)} is not available for this query.`;
    }
  }

  return humanizeBackendCopy(fallback);
}

function unsupportedFilters(
  metadata: ResultMetadata | null | undefined,
): string[] {
  const raw = metadata?.unsupported_filters;
  if (!Array.isArray(raw)) return [];
  return raw
    .map((filter) => (typeof filter === "string" ? filter.trim() : ""))
    .filter(Boolean);
}

function isBarePlayerVsPlayerAmbiguity(
  reason: string | null | undefined,
  metadata: ResultMetadata | null | undefined,
): boolean {
  return (
    reason === "ambiguous_query" &&
    metadata?.ambiguous_intent === "bare_player_vs_player"
  );
}

function isMultiPlayerAvailabilityUnsupported(
  metadata: ResultMetadata | null | undefined,
  detailTexts: string[],
): boolean {
  const filters = unsupportedFilters(metadata);
  if (filters.includes("multi_player_availability")) return true;

  return detailTexts.some((text) =>
    /multi-player availability filters are not supported|combining with-player and without-player filters/i.test(
      text,
    ),
  );
}

export function hasUnverifiedParticipation(
  metadata: ResultMetadata | null | undefined,
  detailTexts: string[],
): boolean {
  const filters = unsupportedFilters(metadata);
  if (filters.includes("availability_status")) return false;
  return filters.includes("unresolved_player_availability") ||
    isMultiPlayerAvailabilityUnsupported(metadata, detailTexts) ||
    detailTexts.some((text) => /^(?:Incomplete|Unqualified) (?:game-day participation|team appearance) coverage for /i.test(text));
}

export function isColumnUnavailableReason(
  text: string | null | undefined,
): boolean {
  return Boolean(columnUnavailableMatch(text));
}

export function isMetricUnavailableNoResult(
  reason: string | null | undefined,
  detailTexts: string[] = [],
): boolean {
  if (isColumnUnavailableReason(reason)) return true;
  if (unsupportedStatCopy(reason)) return true;
  return detailTexts.some(
    (text) =>
      Boolean(columnUnavailableMatch(text)) ||
      Boolean(unsupportedStatCopy(text)),
  );
}

export function formatReadableDateRange(
  start: string | null | undefined,
  end: string | null | undefined,
): string | null {
  if (!start && !end) return null;
  const startParts = parseIsoDateParts(start ?? end);
  const endParts = parseIsoDateParts(end ?? start);
  if (!startParts || !endParts) return start ?? end ?? null;

  if (sameDate(startParts, endParts)) {
    return formatDateParts(startParts);
  }

  if (
    startParts.year === endParts.year &&
    startParts.month === endParts.month
  ) {
    return `${MONTH_LABELS[startParts.month - 1]} ${startParts.day}\u2013${endParts.day}, ${startParts.year}`;
  }

  return `${formatDateParts(startParts)} \u2013 ${formatDateParts(endParts)}`;
}

function isDateNoMatch(
  reason: string | null | undefined,
  metadata: ResultMetadata | null | undefined,
): boolean {
  if (reason !== "no_match") return false;
  return Boolean(noResultDateRange(metadata));
}

function noResultDateRange(
  metadata: ResultMetadata | null | undefined,
): string | null {
  return formatReadableDateRange(metadata?.start_date, metadata?.end_date);
}

function columnUnavailableMessage(
  text: string | null | undefined,
): string | null {
  const match = columnUnavailableMatch(text);
  if (!match) return null;

  const metric = metricLabel(match.metric);
  const context = match.context?.trim();
  if (context) return `${metric} is not available for ${context}.`;

  return `${metric} is not available in the current dataset.`;
}

function columnUnavailableMatch(
  text: string | null | undefined,
): { metric: string; context?: string } | null {
  if (!text) return null;
  const match = text.match(
    /^Column '([^']+)' not available(?: for ([^.]+))?\.?$/i,
  );
  if (!match) return null;
  return { metric: match[1], context: match[2] };
}

function unsupportedStatCopy(
  text: string | null | undefined,
): string | null {
  if (!text) return null;
  const match = text.match(/^Unsupported stat '([^']+)'/i);
  if (!match) return null;
  const metric = metricLabel(match[1]);
  return `${metric} is not available for this query.`;
}

function humanizeBackendCopy(
  text: string,
): string {
  const columnMessage = columnUnavailableMessage(text);
  if (columnMessage) return columnMessage;
  const unsupportedStatMessage = unsupportedStatCopy(text);
  if (unsupportedStatMessage) return unsupportedStatMessage;
  return humanizeIsoDatesInText(text);
}

function humanizeIsoDatesInText(text: string): string {
  return text.replace(
    /(\d{4}-\d{2}-\d{2})(?:\s*(?:to|\u2013|-)\s*(\d{4}-\d{2}-\d{2}))?/g,
    (match, start: string, end?: string) =>
      formatReadableDateRange(start, end ?? start) ?? match,
  );
}

// A compound question asked for several things at once and one of them could
// not run. Say which one; never answer the smaller version instead.
function metricFromMetadata(
  metadata: ResultMetadata | null | undefined,
): string | null {
  if (!metadata) return null;
  // `requested_stat` first: on a refusal it is the only truthful metric, and
  // `stat` is deliberately absent because nothing ran.
  for (const key of [
    "requested_stat",
    "stat",
    "metric",
    "target_stat",
    "target_metric",
  ]) {
    const value = metadata[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return null;
}

function metricLabel(metric: string): string {
  const normalized = metric.trim().toLowerCase();
  const labels: Record<string, string> = {
    ast: "Assists",
    ast_avg: "Assists per game",
    def_rating: "Defensive rating",
    efg_pct: "Effective field-goal percentage",
    fg3_pct: "Three-point percentage",
    fg_pct: "Field-goal percentage",
    net_rating: "Net rating",
    off_rating: "Offensive rating",
    opponent_pts: "Opponent points",
    pace: "Pace",
    pf: "Personal fouls",
    pts: "Points",
    pts_avg: "Points per game",
    reb: "Rebounds",
    reb_avg: "Rebounds per game",
    ts_pct: "True-shooting percentage",
    win_pct: "Winning percentage",
  };
  return labels[normalized] ?? formatColHeader(metric);
}

function suggestedQueryLines(
  metadata: ResultMetadata | null | undefined,
): string[] {
  const direct = Array.isArray(metadata?.suggested_queries)
    ? metadata.suggested_queries
    : [];
  const clarificationOptions = Array.isArray(metadata?.clarification_options)
    ? metadata.clarification_options
        .map((option) =>
          option &&
          typeof option === "object" &&
          "query" in option &&
          typeof option.query === "string"
            ? option.query
            : null,
        )
        .filter((query): query is string => Boolean(query))
    : [];

  return uniqueStrings(
    [...direct, ...clarificationOptions]
      .map(stringValue)
      .filter((query): query is string => Boolean(query)),
  );
}

function metadataNotes(notes: unknown): string[] {
  if (!Array.isArray(notes)) return [];
  return notes.map(stringValue).filter((note): note is string => Boolean(note));
}

function uniqueDetails(details: NoResultDetail[]): NoResultDetail[] {
  const seen = new Set<string>();
  const output: NoResultDetail[] = [];
  for (const detail of details) {
    const text = stringValue(detail.text);
    if (!text) continue;
    const key = `${detail.kind}:${text}`;
    if (seen.has(key)) continue;
    seen.add(key);
    output.push({ kind: detail.kind, text });
  }
  return output;
}

function uniqueStrings(values: string[]): string[] {
  const seen = new Set<string>();
  const output: string[] = [];
  for (const value of values) {
    if (seen.has(value)) continue;
    seen.add(value);
    output.push(value);
  }
  return output;
}

function stringValue(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

interface DateParts {
  year: number;
  month: number;
  day: number;
}

function parseIsoDateParts(value: string | null | undefined): DateParts | null {
  if (!value) return null;
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return null;
  return {
    year: Number(match[1]),
    month: Number(match[2]),
    day: Number(match[3]),
  };
}

function sameDate(a: DateParts, b: DateParts): boolean {
  return a.year === b.year && a.month === b.month && a.day === b.day;
}

function formatDateParts(parts: DateParts): string {
  return `${MONTH_LABELS[parts.month - 1]} ${parts.day}, ${parts.year}`;
}
