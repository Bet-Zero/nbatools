import {
  metricLabels,
  type GameRequest,
  type GameResult,
  type SearchPage,
  type Step,
} from "../api/search";
import { calculationLabels, groupLabels, seasonName } from "./search";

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

function validStep(step: unknown): step is Step {
  if (!record(step)) return false;
  if ("wl" in step)
    return record(step, ["wl"]) && (step.wl === "W" || step.wl === "L");
  if ("last" in step)
    return record(step, ["last"]) && between(step.last, 1, 100000);
  const { min_value: min, max_value: max } = step;
  return (
    record(step, ["stat", "min_value", "max_value"]) &&
    choice(step.stat, metricLabels) &&
    (min != null || max != null) &&
    (min == null || between(min, 0, Number.MAX_SAFE_INTEGER)) &&
    (max == null || between(max, 0, Number.MAX_SAFE_INTEGER)) &&
    (min == null || max == null || min <= max)
  );
}

export function validIds(ids: unknown) {
  return (
    Array.isArray(ids) &&
    ids.length > 0 &&
    ids.length <= 64 &&
    ids.every((id) => between(id, 1, 2147483647)) &&
    new Set(ids).size === ids.length
  );
}

/** Validate only the public shape shared by links and saved questions.
 * All requests still go through server-side validation and coverage checks.
 */
export function validRequest(value: unknown): value is GameRequest {
  if (
    !record(value, [
      "season",
      "season_type",
      "player_ids",
      "steps",
      "metric",
      "calculation",
      "group_by",
      "minimum",
      "rank",
      "limit",
    ])
  )
    return false;
  return (
    typeof value.season === "string" &&
    /^\d{4}-\d\d$/.test(value.season) &&
    value.season === seasonName(Number(value.season.slice(0, 4))) &&
    (value.season_type === "Regular Season" ||
      value.season_type === "Playoffs") &&
    (value.player_ids == null || validIds(value.player_ids)) &&
    Array.isArray(value.steps) &&
    value.steps.length <= 32 &&
    value.steps.every(validStep) &&
    choice(value.metric, metricLabels) &&
    choice(value.calculation, calculationLabels) &&
    choice(value.group_by, groupLabels) &&
    between(value.minimum, 1, 100000) &&
    (value.limit == null || between(value.limit, 1, 100000)) &&
    (value.rank === null ||
      (value.calculation !== "games" &&
        (value.rank === "desc" || value.rank === "asc")))
  );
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
  if (!validRequest(request)) return "";
  // Never copy a draft, query string, debug switches, storage paths or response rows.
  return (
    window.location.origin +
    "/" +
    PREFIX +
    encodeURIComponent(JSON.stringify(page))
  );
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
      (page.drill !== undefined && !between(page.drill, 0, 1_000_000))
    )
      return null;
    return page as unknown as SearchPage;
  } catch {
    return null;
  }
}
