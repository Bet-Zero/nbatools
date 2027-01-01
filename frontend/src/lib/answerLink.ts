import { periodScopes, shotZones, studyDimensions } from "./records";
import type { ResolvedRequest, SearchResult, StudyRequest } from "../api/study";
import { isStudy } from "../api/study";
import {
  measures,
  shapes,
  operations,
  modes,
  clocks,
  ratings as ratingMeasures,
} from "./studies";
import catalog from "../api/statLines.json";
import {
  keyFor,
  floorLabels,
  comparisons,
  cutoffLimits,
  sampleKeyAllowed,
} from "./statLines";
import {
  battleStats,
  metricLabels,
  contexts,
  periods,
  sources,
  sequences,
  dimensions,
  type Metric,
  type GameRequest,
  type SearchPage,
  type SearchInput,
  type Step,
} from "../api/search";
import {
  calculationLabels,
  rates,
  groups,
  canSetAttempts,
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

export function validSeason(value: unknown): value is string {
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
export function validRequest(value: unknown): value is ResolvedRequest {
  if (record(value) && "version" in value) return validStudy(value);
  if (
    !record(value, [
      "season",
      "matchup",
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
      "split_difference",
      "court_minutes",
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
      "include_ties",
    ])
  )
    return false;
  if (value.matchup !== undefined) {
    const m = value.matchup;
    if (
      !record(m) ||
      value.subject !== "team" ||
      value.metric !== "win_pct" ||
      value.calculation !== "record" ||
      value.analysis ||
      value.period ||
      value.player_ids ||
      (value.basis && value.basis !== "game") ||
      value.sequence ||
      value.split_by_player ||
      value.opponent_ids ||
      value.minimum !== 1 ||
      value.min_attempts ||
      value.rank ||
      value.limit ||
      !Array.isArray(value.steps) ||
      value.steps.length
    )
      return false;
    if (m.kind === "matrix") {
      if (!record(m, ["kind", "ranking", "pair"]) || value.group_by !== "team")
        return false;
      if (m.ranking !== undefined) {
        const rule = m.ranking;
        if (
          !record(rule, ["clock", "order", "size"]) ||
          !between(rule.size, 1, 30) ||
          (rule.order !== "asc" && rule.order !== "desc") ||
          (rule.clock !== "entering" &&
            rule.clock !== "final" &&
            !(rule.clock === "as_of" && value.end_date)) ||
          value.team_ids ||
          value.season_type !== "Regular Season" ||
          (value.end_season && value.season !== value.end_season) ||
          (m.pair !== undefined &&
            (!Array.isArray(m.pair) ||
              m.pair.length !== 2 ||
              !validIds(m.pair, 2)))
        )
          return false;
      } else if (
        m.pair !== undefined ||
        !Array.isArray(value.team_ids) ||
        value.team_ids.length < 2 ||
        value.team_ids.length > 16
      )
        return false;
    } else if (
      m.kind !== "frequency" ||
      (value.team_ids != null &&
        (!Array.isArray(value.team_ids) ||
          value.team_ids.length !== 1 ||
          m.denominator !== "eligible")) ||
      (value.group_by !== "all" &&
        !(
          value.group_by === "team" &&
          m.denominator === "eligible" &&
          !m.band
        )) ||
      !record(m, [
        "kind",
        "stat",
        "direction",
        "margin",
        "exact_margin",
        "lose",
        "also_more",
        "secondary_margin",
        "exact_secondary",
        "denominator",
        "band",
        "cuts",
      ]) ||
      (m.also_more !== undefined && m.lose !== undefined) ||
      ![
        m.stat,
        ...(m.also_more === undefined ? [] : [m.also_more]),
        ...(m.lose === undefined ? [] : [m.lose]),
        ...(m.band === undefined ? [] : [m.band]),
      ].every((k) => typeof k === "string" && battleStats.includes(k)) ||
      !between(m.margin, 1, 1000) ||
      (m.exact_margin !== undefined && typeof m.exact_margin !== "boolean") ||
      (m.secondary_margin !== undefined &&
        !between(m.secondary_margin, 1, 1000)) ||
      (m.exact_secondary !== undefined &&
        typeof m.exact_secondary !== "boolean") ||
      (!m.lose &&
        !m.also_more &&
        ((m.secondary_margin ?? 1) !== 1 || m.exact_secondary)) ||
      !(m.direction === "more" || m.direction === "fewer") ||
      !(m.denominator === "eligible" || (m.denominator === "all" && !m.band)) ||
      !Array.isArray(m.cuts) ||
      m.cuts.length > 12 ||
      !!m.cuts.length !== !!m.band ||
      !m.cuts.every(
        (k, i, a) =>
          Number.isFinite(k) && Math.abs(k) <= 100000 && (!i || k > a[i - 1]),
      )
    )
      return false;
  }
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
    (value.court_minutes == null ||
      ((value.court_minutes === "together" ||
        value.court_minutes === "without") &&
        value.basis === "on_off" &&
        !value.analysis &&
        value.metric === "minutes" &&
        (value.calculation === "total" || value.calculation === "average") &&
        Array.isArray(value.player_ids) &&
        value.player_ids.length === 2)) &&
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
    (value.include_ties == null ||
      value.include_ties === false ||
      (value.include_ties === true &&
        !!value.rank &&
        !!value.limit &&
        !value.analysis &&
        !value.matchup)) &&
    (value.rank === null ||
      (value.calculation !== "games" &&
        (value.rank === "desc" || value.rank === "asc"))) &&
    validDirection(value as unknown as GameRequest)
  );
}

/** Direction belongs to a resolved, comparable teammate split only. */
export function validDirection(q: GameRequest) {
  if (q.split_difference === undefined) return true;
  const subject = q.player_ids?.[0];
  const comparable = rates.has(q.metric)
    ? q.metric !== "win_pct" &&
      (q.calculation === "rate" || q.calculation === "average")
    : (q.calculation === "average" || q.calculation === "total") &&
      (!!keyFor(q.metric, q.calculation) ||
        ["game_score", "double_double", "triple_double"].includes(q.metric));
  // Other players can constrain the sample, but neither operand may
  // also be tested for presence (including inside a Boolean expression).
  function independent(step: Step): boolean {
    if ("op" in step) return step.conditions.every(independent);
    return (
      !("player_id" in step) ||
      (step.player_id !== subject && step.player_id !== q.split_by_player)
    );
  }
  return (
    (q.split_difference === "with_minus_without" ||
      q.split_difference === "without_minus_with") &&
    !!q.split_by_player &&
    q.subject !== "team" &&
    q.player_ids?.length === 1 &&
    q.player_ids[0] !== q.split_by_player &&
    groups(q).join() === "player" &&
    (!q.basis || q.basis === "game") &&
    !q.period &&
    !q.sequence &&
    !q.matchup &&
    !q.court_minutes &&
    !q.width &&
    !q.rank &&
    !q.limit &&
    comparable &&
    (!q.min_attempts || canSetAttempts.has(q.metric)) &&
    (!q.analysis ||
      (q.analysis.measures.length === 1 &&
        q.analysis.measures[0] === keyFor(q.metric, q.calculation))) &&
    q.steps.every(independent)
  );
}

// Match the public adapters' aggregate limits on the entire JSON envelope.
// Omitted object fields (undefined) don't count toward the wire budget.
export function budgetError(
  input: SearchInput | { interpret: string; previous: ResolvedRequest },
): string | null {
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

export function shareUrl(result: SearchResult): string {
  const { request, generation, offset, page_size, drill } = result;
  const page: SearchPage = {
    request,
    generation,
    // A local sort is presentation only. Its row offset would point to
    // different names in the unsorted server result.
    offset: "display_order" in result && result.display_order ? 0 : offset,
    page_size: Math.min(page_size, 50),
    drill: drill ?? undefined,
    ...("view" in result
      ? { view: result.view, order_by: result.order_by }
      : {}),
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
        "view",
        "order_by",
      ]) ||
      !validRequest(page.request) ||
      typeof page.generation !== "string" ||
      !/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,159}$/.test(page.generation) ||
      !between(page.offset, 0, 1_000_000) ||
      !between(page.page_size, 1, 50) ||
      (page.drill !== undefined &&
        ((!isStudy(page.request) && page.request.basis === "lineup") ||
          !between(page.drill, 0, 1_000_000))) ||
      (page.view !== undefined &&
        (!isStudy(page.request) ||
          !page.request.stages.some((s) => s.name === page.view)))
    )
      return null;
    if (page.order_by !== undefined) {
      if (
        page.drill !== undefined ||
        !isStudy(page.request) ||
        typeof page.order_by !== "string" ||
        page.order_by.length > 97 ||
        !/^-?[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$/.test(page.order_by)
      )
        return null;
      const view = String(page.view ?? page.request.stages.at(-1)?.name);
      if (
        !shapes(page.request.stages)
          .get(view)
          ?.columns.includes(page.order_by.replace(/^-/, ""))
      )
        return null;
    }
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

/** Check shapes and permitted fields before accepting a saved or shared study.
 * Column dimensions and cardinalities are checked again by the engine. */
function validStudy(value: unknown): value is StudyRequest {
  if (
    !record(value, ["version", "stages"]) ||
    value.version !== "2" ||
    !Array.isArray(value.stages) ||
    !between(value.stages.length, 1, 12)
  )
    return false;
  const name = (v: unknown): v is string =>
    typeof v === "string" &&
    !["constructor", "prototype"].includes(v) &&
    /^[a-z][a-z0-9_]{0,23}$/.test(v);
  const ref = (v: unknown): v is string =>
    typeof v === "string" && v.length <= 96 && v.split(".").every(name);
  const number = (v: unknown) =>
    typeof v === "number" && Number.isFinite(v) && Math.abs(v) <= 100000;
  const operand = (v: unknown) => ref(v) || number(v);
  const list = (
    v: unknown,
    item: (a: unknown) => boolean,
    n = 16,
    min = 0,
  ): v is unknown[] =>
    Array.isArray(v) && between(v.length, min, n) && v.every(item);
  const keys = (v: unknown): v is string[] => list(v, name, 6);
  const positive = (v: unknown) => v === undefined || between(v, 1, 100000);
  const bool = (v: unknown) => v === undefined || typeof v === "boolean";
  const test = (v: unknown) =>
    record(v, ["column", "op", "value"]) &&
    ref(v.column) &&
    choice(v.op, comparisons) &&
    operand(v.value);
  const formula = (v: unknown) =>
    record(v, ["id", "op", "args", "tests"]) &&
    name(v.id) &&
    choice(v.op, operations) &&
    (v.op === "count_if"
      ? v.args === undefined && list(v.tests, test, 12, 1)
      : v.tests === undefined && list(v.args, operand, 2, 2));
  const seen = new Set<string>();
  const prior = (v: unknown) => name(v) && seen.has(v);
  const binding = (v: unknown, date = false) =>
    record(v, date ? ["stage", "on", "op", "column"] : ["stage", "on"]) &&
    prior(v.stage) &&
    record(v.on) &&
    Object.keys(v.on).every(name) &&
    Object.values(v.on).every(name) &&
    (!date ||
      (ref(v.column) && ["lt", "le", "gt", "ge"].includes(String(v.op))));
  const windowFields = (w: unknown) =>
    record(w, [
      "mode",
      "size",
      "clock",
      "reset",
      "max_gap",
      "after",
      "min_age",
      "max_age",
    ]) &&
    choice(w.mode, modes) &&
    (w.mode === "running" ? w.size === undefined : between(w.size, 1, 5000)) &&
    (w.clock === undefined || choice(w.clock, clocks)) &&
    optional(w.reset, ["sample", "season", "career"]) &&
    (w.max_gap === undefined || between(w.max_gap, 1, 365)) &&
    (w.min_age === undefined || between(w.min_age, 1, 100)) &&
    (w.max_age === undefined || between(w.max_age, 1, 100)) &&
    (w.after === undefined || validSteps(w.after));
  const base = ["name", "kind", "rank", "having", "compute"];
  const src = [...base, "season", "season_type", "end_season", "measures"];
  function validSource(s: Record<string, unknown>) {
    if (!optional(s.basis, ["game", "clutch", "shots"])) return false;
    if (
      s.period !== undefined &&
      (!choice(s.period, periodScopes) || (s.basis && s.basis !== "game"))
    )
      return false;
    if (s.basis && s.basis !== "game" && (!s.game_ids || s.end_season))
      return false;
    const shots = s.shots;
    return (
      shots === undefined ||
      (s.basis === "shots" &&
        record(shots, ["zone", "period", "clutch", "assisted_by"]) &&
        (shots.zone === undefined || choice(shots.zone, shotZones)) &&
        (shots.period === undefined || choice(shots.period, periods)) &&
        bool(shots.clutch) &&
        (shots.assisted_by === undefined || validIds(shots.assisted_by)))
    );
  }
  function validStage(s: Record<string, unknown>) {
    if (
      (s.compute !== undefined && !list(s.compute, formula, 12)) ||
      (s.having !== undefined && !list(s.having, test))
    )
      return false;
    const r = s.rank;
    if (
      r !== undefined &&
      (!record(r, [
        "column",
        "order",
        "percentile",
        "weight",
        "within",
        "focus_id",
        "top",
      ]) ||
        !ref(r.column) ||
        !bool(r.percentile) ||
        (r.order !== "asc" && r.order !== "desc") ||
        !positive(r.top) ||
        (r.focus_id !== undefined &&
          (!between(r.focus_id, 1, 2147483647) || r.top !== undefined)) ||
        (r.within !== undefined && !keys(r.within)) ||
        (r.weight !== undefined && !ref(r.weight)))
    )
      return false;
    switch (s.kind) {
      case "match":
        return (
          record(s, [...base, "left", "right", "mode", "on"]) &&
          prior(s.left) &&
          prior(s.right) &&
          optional(s.mode, ["pair", "benchmark"]) &&
          keys(s.on)
        );
      case "derive":
        return record(s, [...base, "source"]) && prior(s.source);
      case "summary":
        return (
          record(s, [...base, "source", "by", "metrics", "count_empty"]) &&
          bool(s.count_empty) &&
          prior(s.source) &&
          keys(s.by) &&
          (!s.count_empty || !s.by.length) &&
          list(
            s.metrics,
            (m) =>
              record(m, ["id", "op", "column", "weight"]) &&
              name(m.id) &&
              (!s.count_empty || m.op === "count" || m.op === "distinct") &&
              typeof m.op === "string" &&
              [
                "count",
                "distinct",
                "sum",
                "mean",
                "median",
                "sd",
                "min",
                "max",
              ].includes(m.op) &&
              (m.op === "count" ? m.column === undefined : ref(m.column)) &&
              (m.weight === undefined || (m.op === "mean" && ref(m.weight))),
            12,
            1,
          )
        );
      case "ratings":
      case "games":
        break;
      default:
        return false;
    }
    if (
      !validSeason(s.season) ||
      (s.end_season != null &&
        (!validSeason(s.end_season) || s.end_season < s.season)) ||
      !(s.season_type === "Regular Season" || s.season_type === "Playoffs")
    )
      return false;
    if (s.kind === "ratings")
      return (
        record(s, [...src, "player_ids"]) &&
        (s.player_ids === undefined || validIds(s.player_ids)) &&
        list(
          s.measures,
          (k) => choice(k, ratingMeasures) && !(s.player_ids && k === "pace"),
          4,
          1,
        ) &&
        new Set(s.measures).size === s.measures.length
      );
    return (
      record(s, [
        ...src,
        "period",
        "basis",
        "shots",
        "start_date",
        "end_date",
        "subject",
        "player_ids",
        "team_ids",
        "opponent_ids",
        "game_ids",
        "by",
        "steps",
        "opposed",
        "member",
        "boundary",
        "window",
        "bands",
        "grid",
        "subtotals",
        "minimums",
      ]) &&
      validSource(s) &&
      optional(s.subject, ["player", "team"]) &&
      validDay(s.start_date) &&
      validDay(s.end_date) &&
      [s.player_ids, s.team_ids, s.opponent_ids].every(
        (v) => v == null || validIds(v),
      ) &&
      (s.game_ids == null ||
        list(
          s.game_ids,
          (v) => typeof v === "string" && /^\d{10}$/.test(v),
          64,
          1,
        )) &&
      list(s.measures, (k) => choice(k, measures), 20, 1) &&
      (s.steps === undefined || validSteps(s.steps)) &&
      bool(s.opposed) &&
      bool(s.grid) &&
      (s.member === undefined || binding(s.member)) &&
      (s.boundary === undefined || binding(s.boundary, true)) &&
      (s.window === undefined || windowFields(s.window)) &&
      (s.subtotals === undefined || keys(s.subtotals)) &&
      list(
        s.by === undefined ? [] : s.by,
        (k) => choice(k, studyDimensions),
        4,
      ) &&
      list(
        s.bands === undefined ? [] : s.bands,
        (b) =>
          record(b, ["stat", "id", "cuts"]) &&
          name(b.id) &&
          name(b.stat) &&
          list(b.cuts, number, 12, 1),
        2,
      ) &&
      list(
        s.minimums === undefined ? [] : s.minimums,
        (m) =>
          record(m, ["stat", "by", "minimum"]) &&
          choice(m.stat, floorLabels) &&
          between(m.minimum, 1, 100000) &&
          list(m.by, (k) => choice(k, studyDimensions), 4, 1),
        8,
      )
    );
  }
  const stages = value.stages;
  for (const stage of stages) {
    if (
      !record(stage) ||
      !name(stage.name) ||
      seen.has(stage.name) ||
      !validStage(stage)
    )
      return false;
    if (stage.kind === "summary" && stage.count_empty) {
      const summary = stage as Extract<
        StudyRequest["stages"][number],
        { kind: "summary" }
      >;
      const source = shapes(stages.slice(0, seen.size)).get(summary.source);
      const columns = summary.metrics.map((m) => m.id);
      if (
        !source ||
        new Set(columns).size !== columns.length ||
        columns.some((c) =>
          ["rank", "ties", "percentile", "equal"].includes(c),
        ) ||
        summary.metrics.some(
          (m) => m.op === "distinct" && !source.keys.includes(m.column!),
        )
      )
        return false;
    }
    if (record(stage.rank) && stage.rank.focus_id !== undefined) {
      // Focus narrows the final display only. Filtering before ranking would
      // give a selected player a misleading rank of one.
      if (stage !== stages.at(-1)) return false;
      const last = stage as StudyRequest["stages"][number];
      if (
        (last.kind !== "games" && last.kind !== "ratings") ||
        last.player_ids ||
        (last.kind === "games" &&
          (last.team_ids || last.subtotals?.length || last.grid))
      )
        return false;
      const rank = last.rank!;
      const within = rank.within ?? [];
      const shape = shapes([last]).get(last.name)!;
      const remaining = shape.keys.filter((k) => !within.includes(k));
      if (
        new Set(shape.keys).size !== shape.keys.length ||
        new Set(within).size !== within.length ||
        !within.every((k) => shape.keys.includes(k)) ||
        (last.kind === "games" &&
          remaining[0] !== (last.subject ?? "player")) ||
        remaining.length !== 1 ||
        !["player", "team"].includes(remaining[0]) ||
        !shape.columns.includes(rank.column) ||
        rank.column === "percentile" ||
        (rank.weight !== undefined &&
          (!rank.percentile ||
            (rank.weight !== "equal" &&
              (!shape.columns.includes(rank.weight) ||
                ["percentile", "first_date", "last_date"].includes(
                  rank.weight,
                )))))
      )
        return false;
    }
    seen.add(stage.name);
  }
  return true;
}
