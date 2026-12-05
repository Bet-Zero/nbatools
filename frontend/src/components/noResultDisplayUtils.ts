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

const DATE_NO_MATCH_QUERIES = [
  "Who leads the NBA in points per game this season?",
  "What were the biggest scoring games this week?",
];

const RECENT_DEFENSE_ALTERNATIVES = [
  "Which teams have the best record recently?",
  "Lakers held opponents under 100 points this season",
];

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

// The blocker ids the metric boundary raises. They are stable identifiers for
// the backend and for tests, never product copy: each one already has human
// wording on the card, so a Details entry naming the id is a leak, not a
// detail. Kept in sync with BOUNDARY_FILTERS in _leaderboard_eligibility.py.
const LEADERBOARD_BOUNDARY_IDS = [
  "leaderboard_metric_required",
  "leaderboard_aggregation_unsupported",
  "leaderboard_request_unclear",
  "leaderboard_multiple_metrics_unsupported",
  "leaderboard_metric_unavailable_for_scope",
  // The compound event/filter boundary. Same contract: the card already says
  // everything it has to say, so a Details entry naming the id is a leak.
  // Kept in sync with COMPOUND_EVENT_BOUNDARY_FILTERS in
  // _compound_event_authorization.py.
  "compound_event_request_unexecutable",
] as const;

export function buildNoResultDetails(
  notes: string[] = [],
  caveats: string[] = [],
  metadata?: ResultMetadata | null,
): NoResultDetail[] {
  // A boundary refusal already says everything it has to say in the headline
  // copy. Its remaining notes are the internal record of the same decision, so
  // opening Details would only repeat the message in the product's own
  // vocabulary of blocker ids.
  const boundaryRefusal = unsupportedFilters(metadata).some((filter) =>
    LEADERBOARD_BOUNDARY_IDS.includes(
      filter as (typeof LEADERBOARD_BOUNDARY_IDS)[number],
    ),
  );
  const keep = (text: string): boolean =>
    !boundaryRefusal || !/^unsupported_boundary:/i.test(text.trim());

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

  // Last line of defence: a note that names an internal blocker id is never
  // product copy. The backend's generic "<id> filter is not supported with
  // current data" fallback rendered the identifier verbatim in Details.
  if (LEADERBOARD_BOUNDARY_IDS.some((id) => trimmed.includes(id))) return null;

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
  detailTexts: string[] = [],
): NoResultGuidance {
  const backendQueries = suggestedQueryLines(metadata);
  if (backendQueries.length > 0) {
    return { querySuggestions: backendQueries, nextSteps: [] };
  }

  if (isBarePlayerVsPlayerAmbiguity(reason, metadata)) {
    return {
      querySuggestions: [
        "Compare LeBron and KD this season",
        "LeBron stats vs KD",
      ],
      nextSteps: [],
    };
  }

  if (status === "error" || reason === "error" || reason === "unrouted") {
    return { querySuggestions: [], nextSteps: [] };
  }

  if (isDateNoMatch(reason, metadata)) {
    return {
      querySuggestions: DATE_NO_MATCH_QUERIES,
      nextSteps: ["Try the previous NBA game day", "Try the next NBA game day"],
    };
  }

  if (hasUnsupportedRecentDefensiveRating(reason, metadata, detailTexts)) {
    return {
      querySuggestions: RECENT_DEFENSE_ALTERNATIVES,
      nextSteps: [
        "Use team-record form for recent team performance",
        "Use a named-team opponent-points threshold for defense checks",
      ],
    };
  }

  if (reason === "no_data") {
    return { querySuggestions: [], nextSteps: NO_DATA_STEPS };
  }

  if (reason === "no_match" || !reason) {
    return { querySuggestions: [], nextSteps: GENERIC_NO_MATCH_STEPS };
  }

  return { querySuggestions: [], nextSteps: [] };
}

export function hasGuidedNoResultRecovery(
  reason: string | null | undefined,
  status: string,
  metadata?: ResultMetadata | null,
  detailTexts: string[] = [],
): boolean {
  const guidance = buildNoResultGuidance(reason, status, metadata, detailTexts);
  return guidance.querySuggestions.length > 0 || guidance.nextSteps.length > 0;
}

export function readableNoResultMessage(
  fallback: string,
  reason: string | null | undefined,
  metadata: ResultMetadata | null | undefined,
  detailTexts: string[],
): string {
  const unsupportedPhrase = unsupportedPhraseMessage(metadata);
  if (unsupportedPhrase) return unsupportedPhrase;

  const unsupportedBoundary = unsupportedBoundaryMessage(metadata);
  if (unsupportedBoundary) return unsupportedBoundary;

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
    columnUnavailableMessage(reason, metadata) ??
    detailTexts
      .map((text) => columnUnavailableMessage(text, metadata))
      .find(Boolean);
  if (columnMessage) return columnMessage;

  const unsupportedStatMessage =
    unsupportedStatCopy(reason, metadata) ??
    detailTexts
      .map((text) => unsupportedStatCopy(text, metadata))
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

  return humanizeBackendCopy(fallback, metadata);
}

export function unsupportedBoundaryTitle(
  metadata: ResultMetadata | null | undefined,
): string | null {
  const filters = unsupportedFilters(metadata);
  if (filters.includes("team_bench_scoring")) {
    return "Unsupported Summary";
  }
  if (filters.includes("unsupported_concept")) {
    return "Unsupported Question";
  }
  if (filters.includes("player_playoff_appearances")) {
    return "Unsupported Question";
  }
  if (filters.includes("opponent_conference")) {
    return "Unavailable Filter";
  }
  if (
    filters.includes("leaderboard_metric_required") ||
    filters.includes("leaderboard_request_unclear")
  ) {
    return "Which Stat?";
  }
  if (
    filters.includes("leaderboard_aggregation_unsupported") ||
    filters.includes("leaderboard_multiple_metrics_unsupported") ||
    filters.includes("leaderboard_metric_unavailable_for_scope")
  ) {
    return "Unsupported Ranking";
  }
  if (filters.includes("compound_event_request_unexecutable")) {
    return "Unsupported Combination";
  }
  return null;
}

function unsupportedBoundaryMessage(
  metadata: ResultMetadata | null | undefined,
): string | null {
  const filters = unsupportedFilters(metadata);
  if (filters.includes("personal_foul_leaderboard")) {
    return "Personal-foul leaderboards are supported. Try asking for personal fouls or PF and include the season you want ranked.";
  }
  if (filters.includes("rookie_leaderboard")) {
    return "Rookie leaderboards are supported. Try specifying the stat and season you want ranked.";
  }
  if (filters.includes("role_leaderboard")) {
    return "Starter and bench leaderboards are supported. Specify either starter or bench and include the stat you want ranked.";
  }
  if (filters.includes("team_bench_scoring")) {
    return "Team bench-scoring summaries are not supported yet.";
  }
  if (filters.includes("unsupported_concept")) {
    return "That concept is not supported yet. Try a starter query or one of the supported areas on the start screen.";
  }
  if (filters.includes("player_playoff_appearances")) {
    return "Player playoff-appearance counts are not supported yet. Try asking about a team or the league leaderboard.";
  }
  if (filters.includes("opponent_conference")) {
    return "Opponent-conference record filters are not supported yet.";
  }
  // A compound request always loses something more specific than the broader
  // boundary that may also have fired, so its reason is read first.
  if (filters.includes("compound_event_request_unexecutable")) {
    return compoundEventCopy(metadata);
  }
  // A ranking with no stat in it. Naming a metric here would answer a question
  // nobody asked, so ask which one instead.
  if (filters.includes("leaderboard_metric_required")) {
    return "League rankings need a stat to rank by. Try naming one \u2014 for example \u201ctop scorers this season\u201d, \u201cmost rebounds this season\u201d, or \u201cbest defensive teams\u201d.";
  }
  if (filters.includes("leaderboard_aggregation_unsupported")) {
    return aggregationMismatchCopy(metadata);
  }
  if (filters.includes("leaderboard_multiple_metrics_unsupported")) {
    return "A ranking can only be ordered by one stat, and this asks for more than one. Ask for them one at a time \u2014 for example \u201cpoints leaders this season\u201d, then \u201crebounds leaders this season\u201d.";
  }
  if (filters.includes("leaderboard_metric_unavailable_for_scope")) {
    const stat = metricFromMetadata(metadata);
    const named = stat ? metricLabel(stat) : "This stat";
    return `${named} is not available for that time range or filter, and no other stat was substituted for it. Try a single season, or another supported stat.`;
  }
  // Covers two shapes: wording the ranking cannot express ("top three point
  // shooters"), and a bare context fragment with nothing to apply it to
  // ("clutch stats"). Both need the same thing said - name who you mean and
  // the stat - so the copy asks for both rather than guessing which is missing.
  if (filters.includes("leaderboard_request_unclear")) {
    return "This does not say enough to rank on its own, so answering it would mean guessing at the question. Name the player or team you mean and the stat you want \u2014 for example \u201cTatum clutch stats\u201d or \u201ctop scorers this season\u201d.";
  }
  return null;
}


// How each leaderboard actually ranks, in the reader's words.
const AGGREGATION_PHRASE: Record<string, string> = {
  total: "by season total",
  per_game: "per game",
  rate: "as a rate",
  count: "as a season count",
  single_game: "one game at a time",
};

// What the reader asked for, named the same way.
const REQUESTED_PHRASE: Record<string, string> = {
  total: "a season-total",
  per_game: "a per-game",
  rate: "a rate",
  count: "a season-count",
  single_game: "a single-game",
};

function aggregationMismatchCopy(
  metadata: ResultMetadata | null | undefined,
): string {
  // Direction-specific. The old copy said "is ranked per game, so a season
  // total is not available" for every aggregation refusal, which is exactly
  // backwards for a per-game request against a total-backed stat like minutes.
  const stat = metricFromMetadata(metadata);
  const label = stat ? metricLabel(stat) : null;
  const requested = stringValue(metadata?.requested_aggregation) ?? "";
  const available = stringValue(metadata?.available_aggregation) ?? "";
  const ranks = AGGREGATION_PHRASE[available];
  const asked = REQUESTED_PHRASE[requested];

  if (ranks && asked) {
    const subject = label ?? "This stat";
    const named = label ? `${label.toLowerCase()} ` : "";
    const suggestion =
      available === "total"
        ? ` Try the season-total form \u2014 for example \u201ctotal ${named}leaders this season\u201d.`
        : available === "per_game"
          ? ` Try the per-game form \u2014 for example \u201c${named}per game leaders this season\u201d.`
          : available === "single_game"
            ? ` Try the single-game form \u2014 for example \u201cmost ${named}in a game this season\u201d.`
            : "";
    return `${subject} is ranked ${ranks} here, so ${asked} ${named}leaderboard is not available.${suggestion}`;
  }

  // No direction recorded: say only what is certainly true.
  const subject = label ?? "This stat";
  return `${subject} is not ranked by the aggregation this asks for, and no other aggregation was substituted for it.`;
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

function unsupportedPhraseMessage(
  metadata: ResultMetadata | null | undefined,
): string | null {
  const query = String(metadata?.query_text ?? "").toLowerCase();
  if (query.includes("cooled off")) {
    return 'I couldn\'t interpret "cooled off" as a supported stat query yet.';
  }
  return null;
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
  metadata: ResultMetadata | null | undefined,
  detailTexts: string[] = [],
): boolean {
  if (isColumnUnavailableReason(reason)) return true;
  if (unsupportedStatCopy(reason, metadata)) return true;
  return detailTexts.some(
    (text) =>
      Boolean(columnUnavailableMatch(text)) ||
      Boolean(unsupportedStatCopy(text, metadata)),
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

function hasUnsupportedRecentDefensiveRating(
  reason: string | null | undefined,
  metadata: ResultMetadata | null | undefined,
  detailTexts: string[],
): boolean {
  if (reason !== "unsupported") return false;
  if (metricFromMetadata(metadata) !== "def_rating") return false;
  if (!isTeamLeaderboardRoute(metadata)) return false;
  if (!hasRecentWindow(metadata)) return false;
  return detailTexts.some((text) => columnUnavailableMatch(text));
}

function isTeamLeaderboardRoute(metadata: ResultMetadata | null | undefined) {
  return metadata?.route === "season_team_leaders";
}

function hasRecentWindow(metadata: ResultMetadata | null | undefined): boolean {
  if (metadata?.start_date || metadata?.end_date) return true;
  const filters = metadata?.applied_filters;
  if (!Array.isArray(filters)) return false;
  return filters.some((filter) => {
    const kind = String(filter.kind ?? "").toLowerCase();
    const label = String(filter.label ?? "").toLowerCase();
    return kind === "window" || label.includes("last n");
  });
}

function columnUnavailableMessage(
  text: string | null | undefined,
  metadata: ResultMetadata | null | undefined,
): string | null {
  const match = columnUnavailableMatch(text);
  if (!match) return null;

  const metric = metricLabel(match.metric);
  const context = match.context?.trim();
  if (context) return `${metric} is not available for ${context}.`;

  if (
    match.metric.toLowerCase() === "def_rating" &&
    isTeamLeaderboardRoute(metadata) &&
    hasRecentWindow(metadata)
  ) {
    return `${metric} is not available for recent team leaderboards in the current dataset.`;
  }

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
  metadata: ResultMetadata | null | undefined,
): string | null {
  if (!text) return null;
  const match = text.match(/^Unsupported stat '([^']+)'/i);
  if (!match) return null;
  const metric = metricLabel(match[1]);
  const route = metadata?.route;
  if (route === "season_team_leaders") {
    return `${metric} is not available for team leaderboards in the current dataset.`;
  }
  return `${metric} is not available for this query.`;
}

function humanizeBackendCopy(
  text: string,
  metadata: ResultMetadata | null | undefined,
): string {
  const columnMessage = columnUnavailableMessage(text, metadata);
  if (columnMessage) return columnMessage;
  const unsupportedStatMessage = unsupportedStatCopy(text, metadata);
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
function compoundEventCopy(
  metadata: ResultMetadata | null | undefined,
): string {
  const availability = metadata?.unsupported_availability;
  if (availability && typeof availability === "object") {
    const named = [availability.without_player, availability.with_player]
      .filter((value): value is string => typeof value === "string" && !!value)
      .join(" and ");
    if (named) {
      return `Filtering this ranking by whether ${named} played is not supported, and no unfiltered version was returned. Team records do support it \u2014 try \u201cLakers record without LeBron\u201d.`;
    }
    if (typeof availability.condition === "string") {
      return `This asks to filter by ${availability.condition}, which is not available, and no unfiltered version was returned. Try the same question without that condition.`;
    }
  }

  const requestedStat = metadata?.requested_stat;
  if (typeof requestedStat === "string" && requestedStat) {
    const scope =
      typeof metadata?.unsupported_scope === "string"
        ? metadata.unsupported_scope
        : "this ranking";
    return `${metricLabel(requestedStat)} cannot be used to order ${scope}, and no other stat was substituted for it. Try ranking by it on its own \u2014 for example \u201cmost efficient players this season\u201d.`;
  }

  const conditions = conditionPhrases(metadata);
  if (conditions.length) {
    const listed = conditions.join(" and ");
    return `This asks for ${listed}, and does not say what to do with them. Add what you want ranked \u2014 for example \u201cmost games with ${listed}\u201d.`;
  }

  return "Part of this question could not be answered as asked, and no smaller version of it was answered instead.";
}

// The stated event conditions, in the reader's words. Rendered whole or not at
// all: naming one of two would be the reduction the refusal exists to avoid.
function conditionPhrases(
  metadata: ResultMetadata | null | undefined,
): string[] {
  const conditions = metadata?.requested_event_conditions;
  if (!Array.isArray(conditions) || conditions.length === 0) return [];
  const phrases: string[] = [];
  for (const condition of conditions) {
    if (!condition || typeof condition !== "object") return [];
    if (typeof condition.special_event === "string") {
      phrases.push(formatColHeader(condition.special_event).toLowerCase());
      continue;
    }
    const stat = condition.stat;
    if (typeof stat !== "string") return [];
    const label = metricLabel(stat).toLowerCase();
    if (typeof condition.min_value === "number") {
      phrases.push(`${condition.min_value}+ ${label}`);
    } else if (typeof condition.max_value === "number") {
      phrases.push(`under ${Math.ceil(condition.max_value)} ${label}`);
    } else {
      return [];
    }
  }
  return phrases;
}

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
