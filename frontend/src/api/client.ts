import { validNotes, type NoteSource } from "./notes";
/**
 * Typed API client for the nbatools local API.
 *
 * All calls go to the same origin by default (API served on same host).
 * In Vite dev mode, the proxy in vite.config.ts forwards every contracted
 * public route plus the explicit local-only operator routes to FastAPI.
 */

import type {
  AdminFeedbackFilters,
  AdminFeedbackGroupDetailResponse,
  AdminFeedbackGroupsResponse,
  AdminFeedbackTriagePayload,
  AdminFeedbackTriageResponse,
  ErrorResponse,
  FreshnessResponse,
  HealthResponse,
  QueryFeedbackPayload,
  QueryFeedbackResponse,
} from "./types";
import {
  validGameEvidence,
  withinGameSelection,
  validStudyRow,
  validBandKeys,
  sameSplit,
  sameDirection,
  validDisplayOrder,
} from "./searchEvidence";
import type {
  Game,
  GameResult,
  SearchInput,
  GameRequest,
  Identities,
} from "./search";
import { isStudy, type ResolvedRequest, type SearchResult } from "./study";
import { budgetError, record, validRequest } from "../lib/answerLink";
import { ApiRequestError, retryAfterSeconds } from "./requestError";
import { directoryRevision, resetDirectory } from "./dataRevision";
import { forgetPending, shareRead } from "./inFlight";
import { recordQueryResponse } from "./collectionBudget";
import { clearAnswers, rememberAnswer } from "./answerCache";
import { clearGameLogs } from "./logCache";

const BASE = "";

function bodyPreview(body: string): string {
  const cleaned = body.replace(/\s+/g, " ").trim();
  if (!cleaned) return "empty response body";
  return cleaned.length > 180 ? `${cleaned.slice(0, 177)}...` : cleaned;
}

function isErrorResponse(value: unknown): value is ErrorResponse {
  return (
    record(value) &&
    (typeof value.detail === "string" || typeof value.error === "string") &&
    (value.detail == null || typeof value.detail === "string") &&
    (value.error === undefined || typeof value.error === "string") &&
    (value.problem === undefined ||
      (record(value.problem) &&
        typeof value.problem.kind === "string" &&
        (value.problem.missing_boxes === undefined ||
          (value.error === "missing_evidence" &&
            value.problem.kind === "evidence" &&
            (value.problem.missing_boxes === "team" ||
              value.problem.missing_boxes === "player"))) &&
        (value.problem.resolve_as === undefined ||
          value.problem.resolve_as === "player" ||
          value.problem.resolve_as === "player_id") &&
        (value.problem.clause === undefined ||
          (typeof value.problem.clause === "string" &&
            value.problem.clause.length <= 120))))
  );
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  let body: string;
  try {
    res = await fetch(BASE + url, init);
    body = await res.text();
  } catch (err) {
    const aborted =
      typeof err === "object" &&
      err !== null &&
      "name" in err &&
      err.name === "AbortError";
    if (init?.signal?.aborted || aborted) throw err;
    throw new ApiRequestError(
      "The connection was interrupted. Try again when you're online.",
      "network_error",
    );
  }
  const requestId =
    res.headers?.get("X-Request-ID") ??
    res.headers?.get("X-Vercel-Id") ??
    undefined;
  const retryAfter = retryAfterSeconds(res.headers?.get("Retry-After"));
  const search = url === "/query" || url === "/structured-query";
  if (search && res.status !== 429) recordQueryResponse();
  const failure = (
    message: string,
    code: string,
    problem?: ErrorResponse["problem"],
  ) => {
    if (search && res.status === 504)
      return new ApiRequestError(
        "The server timed out before it returned an answer.",
        "execution_timeout",
        res.status,
        requestId,
        retryAfter,
      );
    if (search && res.status === 429)
      return new ApiRequestError(
        "This search reached the request limit. Wait a moment, then try again.",
        "rate_limited",
        res.status,
        requestId,
        retryAfter,
      );
    if (
      search &&
      (code === "invalid_response" ||
        code === "http_error" ||
        (res.status >= 500 && code !== "execution_timeout"))
    ) {
      return new ApiRequestError(
        "The search service could not provide an answer. Try again.",
        code,
        res.status,
        requestId,
        retryAfter,
      );
    }
    return new ApiRequestError(
      message,
      code,
      res.status,
      requestId,
      retryAfter,
      problem,
    );
  };
  let data: unknown = null;

  if (body.trim()) {
    try {
      data = JSON.parse(body);
    } catch {
      if (res.status === 504) {
        throw failure(
          "The server timed out before it returned an answer.",
          "execution_timeout",
        );
      }
      throw failure(
        `HTTP ${res.status} returned non-JSON response: ${bodyPreview(body)}`,
        "invalid_response",
      );
    }
  }

  if (!res.ok) {
    if (search && res.status === 409) resetEvidence();
    if (isErrorResponse(data)) {
      throw failure(
        data.detail ?? data.error ?? `HTTP ${res.status}`,
        data.error ?? "http_error",
        data.problem,
      );
    }
    if (res.status === 504) {
      throw failure(
        "The server timed out before it returned an answer.",
        "execution_timeout",
      );
    }
    throw failure(`HTTP ${res.status}: ${bodyPreview(body)}`, "http_error");
  }

  if (data === null) {
    throw failure(
      `HTTP ${res.status}: empty response body`,
      "invalid_response",
    );
  }

  return data as T;
}

function adminHeaders(adminToken?: string): HeadersInit {
  const headers: Record<string, string> = {};
  if (adminToken?.trim()) {
    headers["X-NBATools-Admin-Token"] = adminToken.trim();
  }
  return headers;
}

function adminJsonHeaders(adminToken?: string): HeadersInit {
  return {
    "Content-Type": "application/json",
    ...adminHeaders(adminToken),
  };
}

function adminFeedbackQuery(filters?: AdminFeedbackFilters): string {
  const params = new URLSearchParams();
  Object.entries(filters ?? {}).forEach(([key, value]) => {
    const text = String(value ?? "").trim();
    if (text) params.set(key, text);
  });
  const query = params.toString();
  return query ? `?${query}` : "";
}

function currentSourcePage(): string {
  if (typeof window === "undefined") return "/";
  return window.location.pathname || "/";
}

export async function fetchHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health");
}

export async function postQueryFeedback(
  payload: QueryFeedbackPayload,
): Promise<QueryFeedbackResponse> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-NBATools-Source-Page": payload.source_page ?? currentSourcePage(),
  };
  if (payload.submission_id) {
    headers["X-NBATools-Idempotency-Key"] = payload.submission_id;
  }
  return request<QueryFeedbackResponse>("/query-feedback", {
    method: "POST",
    headers,
    body: JSON.stringify({
      ...payload,
      source_page: payload.source_page ?? currentSourcePage(),
    }),
  });
}

export async function fetchFreshness(options?: {
  signal?: AbortSignal;
  verify?: boolean;
}): Promise<FreshnessResponse> {
  const revision = directoryRevision();
  const info =
    options?.verify && options.signal
      ? await shareRead("freshness", options.signal, (signal) =>
          request<FreshnessResponse>("/freshness", {
            signal,
            cache: "no-store",
          }),
        )
      : await request<FreshnessResponse>(
          "/freshness",
          options?.signal ? { signal: options.signal } : undefined,
        );
  options?.signal?.throwIfAborted();
  const active = info.active_generation;
  if (
    revision === directoryRevision() &&
    typeof active === "string" &&
    active &&
    activeGeneration &&
    activeGeneration !== active
  ) {
    resetEvidence();
    activeGeneration = active;
  }
  return info;
}

export async function fetchAdminFeedbackGroups(
  filters?: AdminFeedbackFilters,
  options?: { adminToken?: string },
): Promise<AdminFeedbackGroupsResponse> {
  return request<AdminFeedbackGroupsResponse>(
    `/api/admin/feedback/groups${adminFeedbackQuery(filters)}`,
    { headers: adminHeaders(options?.adminToken) },
  );
}

export async function fetchAdminFeedbackGroupDetail(
  groupId: string,
  options?: { adminToken?: string },
): Promise<AdminFeedbackGroupDetailResponse> {
  return request<AdminFeedbackGroupDetailResponse>(
    `/api/admin/feedback/groups/${encodeURIComponent(groupId)}`,
    { headers: adminHeaders(options?.adminToken) },
  );
}

export async function fetchAdminFeedbackTriage(
  groupId: string,
  options?: { adminToken?: string },
): Promise<AdminFeedbackTriageResponse> {
  return request<AdminFeedbackTriageResponse>(
    `/api/admin/feedback/groups/${encodeURIComponent(groupId)}/triage`,
    { headers: adminHeaders(options?.adminToken) },
  );
}

export async function saveAdminFeedbackTriage(
  groupId: string,
  payload: AdminFeedbackTriagePayload,
  options?: { adminToken?: string },
): Promise<AdminFeedbackTriageResponse> {
  return request<AdminFeedbackTriageResponse>(
    `/api/admin/feedback/groups/${encodeURIComponent(groupId)}/triage`,
    {
      method: "PUT",
      headers: adminJsonHeaders(options?.adminToken),
      body: JSON.stringify(payload),
    },
  );
}

function validNames(names: Pick<Identities, "players" | "teams">) {
  return [names.players, names.teams].every(
    (entries) =>
      Array.isArray(entries) &&
      entries.every(
        (entry) =>
          Number.isSafeInteger(entry?.id) && typeof entry.name === "string",
      ),
  );
}

function validStats(value: unknown) {
  return (
    record(value) &&
    Object.values(value).every(
      (entry) =>
        entry == null || typeof entry === "string" || Number.isFinite(entry),
    )
  );
}

function validGame(game: Game) {
  return (
    typeof game?.game_id === "string" &&
    typeof game.game_date === "string" &&
    (game.wl === "W" || game.wl === "L") &&
    Number.isSafeInteger(game.team_id) &&
    Number.isSafeInteger(game.opponent_team_id) &&
    game.opponent_team_id !== game.team_id &&
    (game.stats === undefined || validStats(game.stats)) &&
    (game.participants === undefined ||
      (Array.isArray(game.participants) &&
        game.participants.every(
          (player) =>
            Number.isSafeInteger(player?.player_id) &&
            (player.player_name == null ||
              typeof player.player_name === "string") &&
            (player.side === "team" || player.side === "opponent") &&
            ["played", "did_not_play", "unknown"].includes(
              player.participation,
            ) &&
            (player.appearance_team_abbr == null ||
              typeof player.appearance_team_abbr === "string") &&
            validStats(player.stats),
        )))
  );
}

function matchesCompanion(result: GameResult, page: SearchInput) {
  const other = result.counterpart;
  if (!other) return true;
  if (other.counterpart) return false;
  if (result.drill == null)
    return matchesPage(other, page) && sameSplit(result, other);
  if (
    !("request" in page) ||
    !page.pair_logs ||
    result.drill !== 0 ||
    result.offset
  )
    return false;
  const games = result.rows[0]?.value;
  if (!Array.isArray(games)) return false;
  const room = result.page_size - games.length;
  return (
    room > 0 &&
    matchesPage(other, { ...page, pair_logs: false, page_size: room }) &&
    sameSplit(result, other, room) &&
    [result, other].every((log) => {
      const row = log.rows[0];
      return (
        log.complete &&
        !log.has_more &&
        log.rows.length === 1 &&
        Array.isArray(row.value) &&
        row.value.length > 0 &&
        row.value.length <= log.page_size &&
        row.value.length === row.sample.performances &&
        row.game_ids.length === row.value.length &&
        row.value.every((g, i) => g.game_id === row.game_ids[i])
      );
    })
  );
}

function matchesPage(result: SearchResult, page: SearchInput): boolean {
  const settings = "query" in page ? null : page;
  if ("view" in result)
    return !!(
      validRequest(result.request) &&
      isStudy(result.request) &&
      (!settings || isStudy(settings.request)) &&
      result.view === (settings?.view ?? result.request.stages.at(-1)?.name) &&
      result.offset === (settings?.offset ?? 0) &&
      result.drill === (settings?.drill ?? null) &&
      result.page_size === (page.page_size ?? 20) &&
      typeof result.cutoff === "string" &&
      typeof result.has_more === "boolean" &&
      typeof result.complete === "boolean" &&
      Number.isSafeInteger(result.group_count) &&
      validNotes(result.notes, result.note_info) &&
      record(result.columns) &&
      Array.isArray(result.stages) &&
      result.stages.length === result.request.stages.length &&
      result.stages.every(
        (s, i) =>
          s?.name === result.request.stages[i].name &&
          validNotes(s.notes, s.note_info) &&
          validBandKeys(result.request.stages[i], s.band_keys) &&
          record(s.excluded),
      ) &&
      Array.isArray(result.rows) &&
      result.rows.length <= result.page_size &&
      result.rows.every(validStudyRow) &&
      (!result.identities || validNames(result.identities)) &&
      validDisplayOrder(result, settings?.order_by) &&
      (result.drill == null
        ? result.support === null
        : result.support &&
          Array.isArray(result.support.records) &&
          result.support.records.length <= result.page_size &&
          result.support.records.every((r) =>
            r?.game
              ? validGame(r.game)
              : !!r?.rating && validStudyRow(r.rating),
          ))
    );
  if (settings && isStudy(settings.request)) return false;
  return (
    validRequest(result.request) &&
    sameDirection(
      result.request,
      settings?.request as GameRequest | undefined,
    ) &&
    typeof result.unit === "string" &&
    typeof result.cutoff === "string" &&
    result.offset === (settings?.offset ?? 0) &&
    result.drill === (settings?.drill ?? null) &&
    result.page_size === (page.page_size ?? 20) &&
    typeof result.has_more === "boolean" &&
    (result.context_only === undefined ||
      typeof result.context_only === "boolean") &&
    validNotes(result.notes, result.note_info) &&
    (!result.identities || validNames(result.identities)) &&
    Number.isSafeInteger(result.group_count) &&
    Number.isSafeInteger(result.matched?.performances) &&
    Number.isSafeInteger(result.qualified?.performances) &&
    Array.isArray(result.rows) &&
    result.rows.length <= result.page_size &&
    validGameEvidence(result) &&
    matchesCompanion(result, page) &&
    result.rows.every(
      (row) =>
        Number.isSafeInteger(row?.sample?.performances) &&
        Array.isArray(row.game_ids) &&
        (row.answer_value == null || Number.isFinite(row.answer_value)) &&
        (Array.isArray(row.value)
          ? row.value.every(validGame)
          : row.value === null || Number.isFinite(row.value)),
    )
  );
}

function readSearch<T>(
  url: "/query" | "/structured-query",
  value: object,
  signal: AbortSignal,
) {
  const body = JSON.stringify(value);
  return shareRead(url + " " + body, signal, (shared) =>
    request<T>(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      signal: shared,
    }),
  );
}

export async function runSearch(
  page: SearchInput,
  signal: AbortSignal,
): Promise<SearchResult> {
  if (
    "request" in page &&
    "split_difference" in page.request &&
    !validRequest(page.request)
  )
    throw new ApiRequestError(
      "Check the split and choose one comparable measure.",
      "validation_error",
    );
  const issue = budgetError(page);
  if (issue) throw new ApiRequestError(issue, "validation_error");
  const revision = directoryRevision();
  const { ok, result } = await readSearch<{
    ok: boolean;
    result: SearchResult;
  }>("query" in page ? "/query" : "/structured-query", page, signal);
  if (
    !ok ||
    typeof result?.generation !== "string" ||
    !result.generation ||
    !matchesPage(result, page)
  ) {
    // A generation-bound drill can fail the initial scope check before
    // the log gets to compare the IDs with its parent. Preserve the same
    // stale-selection response without ever admitting the page to cache.
    if (
      ok &&
      result?.generation &&
      !("view" in result) &&
      "request" in page &&
      page.generation &&
      page.drill != null &&
      !isStudy(page.request) &&
      page.request.game_ids?.length &&
      Array.isArray(result.rows)
    ) {
      const selected = new Set(page.request.game_ids);
      if (result.rows.some((row) => !withinGameSelection(row, selected))) {
        throw new ApiRequestError(
          "The selected games changed. Run the question again.",
          "generation_changed",
        );
      }
    }
    throw new ApiRequestError(
      "The service returned an incomplete answer. Please try again.",
      "invalid_response",
    );
  }
  if (
    "generation" in page &&
    page.generation &&
    result.generation !== page.generation
  ) {
    resetEvidence();
    throw new ApiRequestError(
      "The data changed. Run your search again to see the latest version.",
      "generation_changed",
    );
  }
  signal.throwIfAborted();
  observeGeneration(result.generation, revision);
  rememberAnswer(page, result);
  return result;
}

const identities = new Map<
  string,
  { load: Promise<Identities>; expires: number }
>();
function observeGeneration(generation: string, revision: number) {
  if (revision !== directoryRevision() && generation !== activeGeneration) {
    throw new ApiRequestError(
      "The data changed. Run the question again.",
      "generation_changed",
    );
  }
  if (activeGeneration && activeGeneration !== generation) resetEvidence();
  activeGeneration = generation;
}
let activeGeneration: string | undefined;

function resetEvidence() {
  clearAnswers();
  forgetPending();
  clearGameLogs();
  identities.clear();
  boxes.clear();
  activeGeneration = undefined;
  resetDirectory();
}

// A presentation can use the directory already requested for suggestions
// or Guided Search. A cache miss must not create another trip to the API.
export function cachedIdentities(
  season: string,
  seasonType: GameRequest["season_type"],
) {
  const entry = identities.get(season + seasonType);
  return entry && entry.expires > Date.now() ? entry.load : undefined;
}
export function seasonIdentities(
  season: string,
  season_type: GameRequest["season_type"],
) {
  const key = season + season_type;
  const cached = cachedIdentities(season, season_type);
  if (cached) return cached;
  const load = request<Identities>("/structured-query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ identities: { season, season_type } }),
    signal: AbortSignal.timeout(15_000),
  })
    .then((data) => {
      if (!validNames(data)) throw Error("Missing names");
      // A dismissed lookup can finish after a newer search cleared its slot.
      if (identities.get(key)?.load !== load) throw Error("Lookup expired");
      // Standalone Guided searches may start on a newer roster. Do not
      // reuse unversioned labels or let a stale in-flight response win.
      if (!data.generation) identities.delete(key);
      else {
        if (activeGeneration && data.generation !== activeGeneration) {
          resetEvidence();
          identities.set(key, { load, expires: Date.now() + 120_000 });
        }
        activeGeneration = data.generation;
      }
      if (data.clubs)
        data.players = data.players.map((person) => {
          const clubs = data.clubs?.[person.id];
          return Array.isArray(clubs) &&
            clubs.every((c) => typeof c === "string")
            ? { ...person, clubs }
            : person;
        });
      return data;
    })
    .catch((error) => {
      if (identities.get(key)?.load === load) identities.delete(key);
      throw error;
    });
  if (identities.size >= 8) identities.delete(identities.keys().next().value!);
  identities.set(key, { load, expires: Date.now() + 120_000 });
  return load;
}

type Stats = Record<string, number | null>;
export interface GameBox {
  generation: string;
  game_id: string;
  date: string;
  note?: string | null;
  nonparticipants?: {
    status: "listed" | "unavailable" | "unverified";
    inactive_available: boolean;
    inactive_checked: boolean;
  };
  teams: {
    id: number;
    abbr: string;
    venue: string;
    periods?: Stats;
    stats: Stats;
    players: {
      id: number;
      name: string;
      role?: "starter" | "bench" | null;
      participation: "played" | "unknown" | "did_not_play";
      side_disputed?: boolean;
      listing?: "inactive" | "did_not_dress" | "not_with_team" | "did_not_play";
      stats: Stats;
    }[];
  }[];
}
const boxStats = (stats: Stats) =>
  record(stats) &&
  Object.values(stats).every((n) => n === null || Number.isFinite(n));

function verifiedRoster(team: GameBox["teams"][number], seen: Set<number>) {
  return (
    Array.isArray(team.players) &&
    team.players.length > 0 &&
    team.players.every((p) => {
      if (!Number.isSafeInteger(p?.id) || p.id <= 0 || seen.has(p.id))
        return false;
      seen.add(p.id);
      return (
        typeof p.name === "string" &&
        !!p.name.trim() &&
        boxStats(p.stats) &&
        (p.listing === undefined ||
          (p.participation === "did_not_play" &&
            [
              "inactive",
              "did_not_dress",
              "not_with_team",
              "did_not_play",
            ].includes(p.listing))) &&
        (p.side_disputed === undefined ||
          (p.side_disputed === true && p.participation === "unknown")) &&
        (p.participation === "played"
          ? p.role == null || p.role === "starter" || p.role === "bench"
          : (p.participation === "unknown" ||
              p.participation === "did_not_play") &&
            !p.role &&
            Object.keys(p.stats).length === 0)
      );
    })
  );
}
function validPeriodScores(team: GameBox["teams"][number]) {
  if (team.periods == null) return true;
  const scores = team.periods;
  return (
    boxStats(scores) &&
    ["Q1", "Q2", "Q3", "Q4"].every((period) => period in scores) &&
    Object.entries(scores).every(
      ([key, n]) =>
        /^(Q[1-4]|OT)$/.test(key) &&
        n !== null &&
        Number.isSafeInteger(n) &&
        n >= 0,
    ) &&
    Object.values(scores).reduce<number>((n, x) => n + (x ?? 0), 0) ===
      team.stats.pts
  );
}
const boxes = new Map<string, GameBox>();
function checkBox(
  game: Game,
  box: GameBox,
  generation: string,
  includeInactive: boolean,
) {
  const coverage = box?.nonparticipants;
  const seen = new Set<number>();
  if (
    box?.generation !== generation ||
    box.game_id !== game.game_id ||
    box.date !== game.game_date ||
    (box.note != null && typeof box.note !== "string") ||
    (coverage !== undefined &&
      (!["listed", "unavailable", "unverified"].includes(coverage?.status) ||
        typeof coverage.inactive_checked !== "boolean" ||
        typeof coverage.inactive_available !== "boolean" ||
        (coverage.inactive_available && coverage.inactive_checked))) ||
    !Array.isArray(box.teams) ||
    box.teams?.length !== 2 ||
    ![game.team_id, game.opponent_team_id].every((id) =>
      box.teams.some(
        (t) =>
          t?.id === id &&
          typeof t.abbr === "string" &&
          typeof t.venue === "string" &&
          boxStats(t.stats) &&
          verifiedRoster(t, seen),
      ),
    )
  )
    throw Error("The game could not be verified. Refresh the search.");
  const team = box.teams.find((t) => t.id === game.team_id)!,
    opponent = box.teams.find((t) => t.id === game.opponent_team_id)!;
  const { stats } = game;
  const final =
    stats?.final_team_pts ?? (!stats?.period ? stats?.team_pts : null);
  const allowed =
    stats?.final_opp_pts ?? (!stats?.period ? stats?.opp_pts : null);
  if (
    team.id === opponent.id ||
    team.abbr !== game.team_abbr ||
    opponent.abbr !== game.opponent_team_abbr ||
    (final != null && team.stats.pts !== final) ||
    (allowed != null && opponent.stats.pts !== allowed) ||
    typeof team.stats.pts !== "number" ||
    typeof opponent.stats.pts !== "number" ||
    team.stats.pts === opponent.stats.pts ||
    team.stats.pts > opponent.stats.pts !== (game.wl === "W") ||
    !box.teams.every(validPeriodScores) ||
    (team.periods?.OT == null) !== (opponent.periods?.OT == null)
  )
    throw Error("The final did not match the selected game.");
  if (
    includeInactive &&
    (!coverage?.inactive_checked || coverage.status === "unverified")
  )
    throw Error("The season inactive report could not be verified.");
}

function retainBox(key: string, box: GameBox) {
  boxes.set(key, box);
  if (boxes.size > 12) boxes.delete(boxes.keys().next().value!);
}

export async function fetchBox(
  game: Game,
  scope: Pick<GameRequest, "season" | "season_type">,
  generation: string,
  signal: AbortSignal,
  includeInactive = false,
  candidates: Game[] = [],
) {
  const { game_id } = game;
  const season = game.stats?.season ?? scope.season;
  const key = (id: string) =>
    JSON.stringify([generation, season, scope.season_type, id]);
  const prior = boxes.get(key(game_id));
  if (prior && (!includeInactive || prior.nonparticipants?.inactive_checked)) {
    checkBox(game, prior, generation, includeInactive);
    return prior;
  }
  const adjacent = new Map<string, Game>();
  if (!includeInactive) {
    for (const g of candidates) {
      if (
        g.game_id !== game_id &&
        /^00[24]\d{7}$/.test(g.game_id) &&
        (g.stats?.season ?? scope.season) === season &&
        !boxes.has(key(g.game_id))
      )
        adjacent.set(g.game_id, g);
      if (adjacent.size === 3) break;
    }
  }
  const revision = directoryRevision();
  const { box, nearby } = await readSearch<{
    box: GameBox;
    nearby?: GameBox[];
  }>(
    "/structured-query",
    {
      box: {
        generation,
        game_id,
        season,
        season_type: scope.season_type,
        ...(includeInactive ? { include_inactive: true } : {}),
        ...(adjacent.size ? { nearby: [...adjacent.keys()] } : {}),
      },
    },
    signal,
  );
  if (revision !== directoryRevision() && activeGeneration !== generation)
    throw new ApiRequestError(
      "The data changed. Reopen this game on the latest data.",
      "generation_changed",
    );
  checkBox(game, box, generation, includeInactive);
  signal.throwIfAborted();
  // An extra box is optional. Validate it against its own game, including
  // the source season and final score, before allowing a later cache hit.
  if (Array.isArray(nearby) && nearby.length <= adjacent.size) {
    for (const extra of nearby) {
      const source = adjacent.get(extra?.game_id);
      if (!source || boxes.has(key(extra.game_id))) continue;
      try {
        checkBox(source, extra, generation, false);
        retainBox(key(extra.game_id), extra);
      } catch {
        // Fetch this final explicitly if the user opens it.
      }
    }
  }
  retainBox(key(game_id), box);
  return box;
}

// Interpretation is a preview. Only the subsequent generation-pinned
// calculation can replace the answer or enter history.
async function interpret(
  query: string,
  signal: AbortSignal,
  previous?: ResolvedRequest,
  generation?: string,
) {
  if (previous && !validRequest(previous))
    throw new ApiRequestError(
      "Check the previous question before editing.",
      "validation_error",
    );
  const body = { interpret: query, previous };
  const problem =
    budgetError({ query }) ||
    (previous && budgetError({ interpret: query, previous }));
  if (problem) throw new ApiRequestError(problem, "validation_error");
  const revision = directoryRevision();
  const response = await readSearch<unknown>("/structured-query", body, signal);
  signal.throwIfAborted();
  if (
    !record(response) ||
    response.ok !== true ||
    !validRequest(response.request) ||
    (previous && isStudy(response.request) !== isStudy(previous)) ||
    !validNotes(response.notes, response.note_info) ||
    typeof response.generation !== "string" ||
    !response.generation.trim()
  )
    throw new ApiRequestError(
      "Could not transfer this definition. Your original text is unchanged.",
      "invalid_response",
    );
  if (generation && response.generation !== generation) {
    resetEvidence();
    throw new ApiRequestError(
      "The data changed before this edit. Run again to apply it to the latest games.",
      "generation_changed",
    );
  }
  observeGeneration(response.generation, revision);
  return {
    request: response.request,
    notes: response.notes,
    ...(Array.isArray(response.note_info) && {
      note_info: response.note_info as NoteSource["note_info"],
    }),
    generation: response.generation,
  };
}

export async function interpretQuestion(query: string, signal: AbortSignal) {
  return (await interpret(query, signal)).request;
}

export function interpretFollowUp(
  words: string,
  previous: ResolvedRequest,
  generation: string | undefined,
  signal: AbortSignal,
) {
  return interpret(words, signal, previous, generation);
}
