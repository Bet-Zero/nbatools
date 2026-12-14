import catalog from "../api/statLines.json";
import {
  floorLabels,
  comparisons,
  cutoffLimits,
  sampleKeyAllowed,
} from "./statLines";
import {
  metricLabels,
  contexts,
  periods,
  sources,
  sequences,
  dimensions,
  type Metric,
  type GameRequest,
  type GameResult,
  type SearchPage,
  type SearchInput,
  type Step,
} from "../api/search";
import {
  calculationLabels,
  groupLabels,
  seasonName,
  negative,
  individual,
  postseason,
} from "./search";

export function record(
  value: unknown,
  keys?: string[],
): value is Record<string, unknown> {
  return (
    !!value &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    (!keys || Object.keys(value).every((key) => keys.includes(key)))
  );
}

function between(value: unknown, min: number, max: number): value is number {
  return (
    typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value >= min &&
    value <= max
  );
}

function choice(value: unknown, options: object) {
  return typeof value === "string" && Object.hasOwn(options, value);
}

function optional(value: unknown, values: string[]) {
  return (
    value === undefined || (typeof value === "string" && values.includes(value))
  );
}

function validThreshold(step: unknown, presence = false) {
  if (
    !record(step, [
      "stat",
      "min_value",
      "max_value",
      "strict_min",
      "strict_max",
      "owner",
    ])
  )
    return false;
  const { min_value: min, max_value: max } = step;
  const minimum = negative.has(step.stat as Metric) ? -100000 : 0;
  return (
    choice(step.stat, metricLabels) &&
    optional(
      step.owner,
      presence ? ["subject"] : ["subject", "team", "opponent"],
    ) &&
    (min != null || max != null) &&
    (min == null ||
      (typeof min === "number" && min >= minimum && min <= 100000)) &&
    (max == null ||
      (typeof max === "number" && max >= minimum && max <= 100000)) &&
    [step.strict_min, step.strict_max].every(
      (x) => x === undefined || typeof x === "boolean",
    ) &&
    (!step.strict_min || min != null) &&
    (!step.strict_max || max != null) &&
    (min == null || max == null || min <= max)
  );
}

function validSteps(steps: unknown) {
  let remaining = 48;
  function valid(
    step: unknown,
    depth: number,
    forPlayer = false,
  ): step is Step {
    if (!record(step) || depth > 4 || --remaining < 0) return false;
    if ("field" in step) {
      if (
        !record(step, ["field", "value", "side"]) ||
        !choice(step.field, contexts)
      )
        return false;
      const key = step.field as keyof typeof contexts;
      return (
        (!forPlayer || individual.has(key)) &&
        optional(
          step.side,
          individual.has(key) ? ["team"] : ["team", "opponent"],
        ) &&
        contexts[key].values.some((value) => value === step.value)
      );
    }
    if (forPlayer) return validThreshold(step, true);
    if ("wl" in step)
      return record(step, ["wl"]) && (step.wl === "W" || step.wl === "L");
    if ("last" in step)
      return (
        depth === 1 && record(step, ["last"]) && between(step.last, 1, 100000)
      );
    if ("venue" in step)
      return (
        record(step, ["venue"]) &&
        typeof step.venue === "string" &&
        ["home", "away", "neutral"].includes(step.venue)
      );
    if ("ids" in step)
      return (
        record(step, ["ids", "side"]) &&
        validIds(step.ids, 36) &&
        (step.side === "team" || step.side === "opponent")
      );
    if ("op" in step)
      return (
        record(step, ["op", "conditions"]) &&
        typeof step.op === "string" &&
        ["and", "or", "not"].includes(step.op) &&
        Array.isArray(step.conditions) &&
        step.conditions.length >= 1 &&
        step.conditions.length <= (step.op === "not" ? 1 : 16) &&
        step.conditions.every((item) => valid(item, depth + 1))
      );
    if ("player_id" in step) {
      if (
        !record(step, ["player_id", "side", "state", "conditions", "reason"]) ||
        (step.reason != null &&
          (step.state !== "missed" || step.reason !== "reported_rest")) ||
        !between(step.player_id, 1, 2147483647) ||
        !optional(step.state, ["with", "without", "missed"]) ||
        !optional(step.side, ["team", "opponent"])
      )
        return false;
      return (
        step.conditions === undefined ||
        (Array.isArray(step.conditions) &&
          step.conditions.length <= 8 &&
          (!step.conditions.length ||
            (depth < 4 && (!step.state || step.state === "with"))) &&
          step.conditions.every((item) => valid(item, depth + 1, true)))
      );
    }
    return validThreshold(step);
  }
  return (
    Array.isArray(steps) &&
    steps.length <= 32 &&
    steps.every((step) => valid(step, 1))
  );
}

export function validIds(ids: unknown, limit = 64) {
  return (
    Array.isArray(ids) &&
    ids.length > 0 &&
    ids.length <= limit &&
    ids.every((id) => between(id, 1, 2147483647)) &&
    new Set(ids).size === ids.length
  );
}

function validSeason(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /^\d{4}-\d\d$/.test(value) &&
    value === seasonName(Number(value.slice(0, 4)))
  );
}
function validDay(value: unknown) {
  return (
    value == null ||
    (typeof value === "string" &&
      /^\d{4}-\d\d-\d\d$/.test(value) &&
      Number.isFinite(Date.parse(value)) &&
      new Date(value).toISOString().slice(0, 10) === value)
  );
}

/** Only public fields can cross the saved-file or share boundary.
 * Server validation and statistical checks still apply to every submission.
 */
export function validRequest(value: unknown): value is GameRequest {
  if (
    !record(value, [
      "season",
      "analysis",
      "end_season",
      "season_type",
      "start_date",
      "end_date",
      "subject",
      "basis",
      "period",
      "sequence",
      "width",
      "split_by_player",
      "overlap",
      "player_ids",
      "team_ids",
      "opponent_ids",
      "game_ids",
      "steps",
      "metric",
      "calculation",
      "group_by",
      "minimum",
      "min_attempts",
      "rank",
      "limit",
    ])
  )
    return false;
  const by = value.group_by;
  const grouped = Array.isArray(by)
    ? by.length > 0 &&
      by.length <= 4 &&
      by.every((key) => choice(key, dimensions)) &&
      new Set(by).size === by.length
    : choice(by, groupLabels);
  return (
    validSeason(value.season) &&
    (value.end_season == null ||
      (validSeason(value.end_season) &&
        value.end_season >= value.season &&
        Number(value.end_season.slice(0, 4)) -
          Number(value.season.slice(0, 4)) <=
          34)) &&
    validDay(value.start_date) &&
    validDay(value.end_date) &&
    (!value.start_date ||
      !value.end_date ||
      value.end_date >= value.start_date) &&
    (value.season_type === "Regular Season" ||
      value.season_type === "Playoffs") &&
    optional(value.subject, ["player", "team"]) &&
    (value.period == null ||
      (choice(value.period, periods) &&
        !value.sequence &&
        !value.split_by_player)) &&
    (value.split_by_player == null ||
      (!value.sequence && between(value.split_by_player, 1, 2147483647))) &&
    (value.sequence == null ||
      (choice(value.sequence, sequences) &&
        (Array.isArray(by)
          ? by.length === 1 && by[0] === (value.subject ?? "player")
          : by === (value.subject ?? "player")) &&
        (value.sequence === "rolling" || value.calculation === "count"))) &&
    (value.sequence === "rolling"
      ? between(value.width, 1, 100) &&
        !!value.rank &&
        (value.overlap === undefined || typeof value.overlap === "boolean")
      : value.width == null &&
        (value.overlap === undefined || value.overlap === true)) &&
    (value.subject === "team" ||
      !postseason.has(value.calculation as GameRequest["calculation"])) &&
    [value.player_ids, value.team_ids, value.opponent_ids].every(
      (ids) => ids == null || validIds(ids),
    ) &&
    (value.game_ids == null ||
      (Array.isArray(value.game_ids) &&
        value.game_ids.length > 0 &&
        value.game_ids.length <= 64 &&
        value.game_ids.every(
          (id) => typeof id === "string" && /^\d{10}$/.test(id),
        ) &&
        new Set(value.game_ids).size === value.game_ids.length)) &&
    grouped &&
    (value.analysis === undefined || validLine(value)) &&
    (value.basis === undefined || choice(value.basis, sources)) &&
    (value.basis === "lineup"
      ? value.subject === "team" &&
        (by === "lineup" ||
          (Array.isArray(by) && by.length === 1 && by[0] === "lineup")) &&
        (value.player_ids == null || validIds(value.player_ids, 5)) &&
        !value.game_ids &&
        !value.opponent_ids &&
        !value.start_date &&
        !value.end_date &&
        value.minimum === 1
      : by !== "lineup" && (!Array.isArray(by) || !by.includes("lineup"))) &&
    (!value.basis ||
      value.basis === "game" ||
      (!value.period &&
        !value.end_season &&
        !value.sequence &&
        !value.split_by_player &&
        (value.basis === "lineup" || !!value.game_ids))) &&
    (value.basis !== "on_off" ||
      (value.subject !== "team" &&
        (by === "player" ||
          by === "player_venue" ||
          (Array.isArray(by) && by.includes("player"))))) &&
    (value.subject !== "team" ||
      value.basis === "lineup" ||
      (!value.player_ids &&
        value.calculation !== "distinct_players" &&
        by !== "player" &&
        by !== "player_venue" &&
        (!Array.isArray(by) || !by.includes("player")))) &&
    validSteps(value.steps) &&
    choice(value.metric, metricLabels) &&
    choice(value.calculation, calculationLabels) &&
    between(value.minimum, 1, 100000) &&
    (value.min_attempts == null ||
      between(value.min_attempts, 1, 2147483647)) &&
    (value.limit == null || between(value.limit, 1, 100000)) &&
    (value.rank === null ||
      (value.calculation !== "games" &&
        (value.rank === "desc" || value.rank === "asc")))
  );
}

// Match the public adapters' aggregate limits on the entire JSON envelope.
// Omitted object fields (undefined) don't count toward the wire budget.
export function budgetError(input: SearchInput): string | null {
  const english = "query" in input;
  const bytes = new TextEncoder().encode(JSON.stringify(input)).length;
  if (bytes > (english ? 4096 : 8192)) {
    return english
      ? "This question exceeds the 4 KiB request limit. Shorten it and try again."
      : "This search exceeds the 8 KiB request limit. Try fewer filters or IDs.";
  }
  if (english) return null;

  let members = 0,
    elements = 0;
  function fits(value: unknown, depth: number): boolean {
    if (value == null || typeof value !== "object") return true;
    if (depth > 12) return false;
    if (Array.isArray(value)) {
      elements += value.length;
      return elements <= 128 && value.every((child) => fits(child, depth + 1));
    }
    const children = Object.values(value).filter(
      (child) => child !== undefined,
    );
    members += children.length;
    return members <= 192 && children.every((child) => fits(child, depth + 1));
  }
  return fits(input, 0)
    ? null
    : "This search combines too many choices. Try fewer conditions or IDs.";
}

const PREFIX = "#answer=";

export function shareUrl(result: GameResult): string {
  const { request, generation, offset, page_size, drill } = result;
  const page: SearchPage = {
    request,
    generation,
    offset,
    page_size,
    drill: drill ?? undefined,
  };
  // A copied link must pass exactly the same checks as a received link.
  const hash = PREFIX + encodeURIComponent(JSON.stringify(page));
  return sharedPage(hash) ? window.location.origin + "/" + hash : "";
}

export function sharedPage(hash: string): SearchPage | null {
  if (!hash.startsWith(PREFIX) || hash.length > 24584) return null;
  try {
    const decoded = decodeURIComponent(hash.slice(PREFIX.length));
    if (new TextEncoder().encode(decoded).length > 8192) return null;
    const page: unknown = JSON.parse(decoded);
    if (
      !record(page, [
        "request",
        "generation",
        "offset",
        "page_size",
        "drill",
      ]) ||
      !validRequest(page.request) ||
      typeof page.generation !== "string" ||
      !/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,159}$/.test(page.generation) ||
      !between(page.offset, 0, 1_000_000) ||
      !between(page.page_size, 1, 50) ||
      (page.drill !== undefined &&
        (page.request.basis === "lineup" || !between(page.drill, 0, 1_000_000)))
    )
      return null;
    const search = page as unknown as SearchPage;
    return budgetError(search) ? null : search;
  } catch {
    return null;
  }
}

function validLine(request: Record<string, unknown>) {
  const line = request.analysis;
  if (
    !record(line, [
      "version",
      "measures",
      "minimums",
      "having",
      "rank_by",
      "within",
      "top",
    ]) ||
    line.version !== "1"
  )
    return false;
  const { measures, minimums, having, rank_by, within, top } = line;
  if (
    !Array.isArray(measures) ||
    !measures.length ||
    measures.length > 20 ||
    !measures.every((k) => choice(k, catalog)) ||
    new Set(measures).size !== measures.length
  )
    return false;
  const first = catalog[measures[0] as keyof typeof catalog];
  const by =
    request.group_by === "player_venue"
      ? ["player", "venue"]
      : Array.isArray(request.group_by)
        ? request.group_by
        : [request.group_by];
  const subject = request.subject ?? "player";
  const applicable = (key: unknown) =>
    choice(key, dimensions) &&
    sampleKeyAllowed(
      key as keyof typeof dimensions,
      subject === "team",
      request.season_type === "Playoffs",
    );
  return (
    request.metric === first.metric &&
    request.calculation === first.calculation &&
    (!request.basis || request.basis === "game") &&
    !request.period &&
    !request.sequence &&
    !request.split_by_player &&
    request.minimum === 1 &&
    request.min_attempts == null &&
    by.includes(subject) &&
    by.every(applicable) &&
    (request.rank ? measures.includes(rank_by) : rank_by === undefined) &&
    Array.isArray(within) &&
    within.length < by.length &&
    (!within.length || !!rank_by) &&
    within.every((k) => by.includes(k)) &&
    new Set(within).size === within.length &&
    (top === undefined || (!!rank_by && between(top, 1, 100000))) &&
    Array.isArray(minimums) &&
    minimums.length <= 8 &&
    minimums.every(
      (m) =>
        record(m, ["stat", "by", "minimum"]) &&
        choice(m.stat, floorLabels) &&
        between(m.minimum, 1, 100000) &&
        Array.isArray(m.by) &&
        m.by.length <= 4 &&
        m.by.includes(subject) &&
        new Set(m.by).size === m.by.length &&
        m.by.every(applicable),
    ) &&
    new Set(minimums.map((m) => [m.stat, ...[...m.by].sort()].join("/")))
      .size === minimums.length &&
    Array.isArray(having) &&
    having.length <= 16 &&
    having.every(
      (t) =>
        record(t, ["column", "op", "value"]) &&
        measures.includes(t.column) &&
        choice(t.op, comparisons) &&
        typeof t.value === "number" &&
        Number.isFinite(t.value) &&
        t.value >= cutoffLimits(t.column as keyof typeof catalog).min &&
        t.value <= cutoffLimits(t.column as keyof typeof catalog).max,
    )
  );
}
