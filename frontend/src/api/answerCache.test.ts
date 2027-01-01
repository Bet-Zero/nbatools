import { afterEach, it, expect, vi } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { cachedAnswer, clearAnswers, rememberAnswer } from "./answerCache";
import { fetchFreshness, runSearch, seasonIdentities } from "./client";
import type { GameResult, GameRequest } from "./search";
import { newRequest } from "../lib/search";
import useSearch from "../hooks/useSearch";

const request: GameRequest = {
  ...newRequest(),
  season: "2025-26",
  subject: "player",
  rank: null,
  player_ids: [3],
  steps: [{ player_id: 4, state: "without" }, { wl: "W" }],
};
const generation = "cache-test-a";
const page = { request, generation, page_size: 25 };
const assists = {
  ...page,
  request: { ...request, metric: "ast" as const, split_by_player: null },
};

function answer(withPlayer = false): GameResult {
  const points = withPlayer ? [24, 32] : [30, 18, 24];
  const assists = withPlayer ? [3, 8] : [6, 10, 4];
  const sum = (xs: number[]) => xs.reduce((n, x) => n + x, 0);
  const totals = { pts: sum(points), ast: sum(assists) };
  const average = totals.pts / points.length;
  const sample = {
    start_date: "2026-01-02",
    end_date: "2026-01-11",
    players: 1,
    performances: points.length,
    average,
    total: totals.pts,
    totals,
  };
  const row = {
    player_id: 3,
    player_name: "A Player",
    rank: null,
    tied: null,
    venue: null,
    sample,
    game_ids: points.map((_, i) => String(i + (withPlayer ? 11 : 1))),
    line: { pts: average, ast: totals.ast / points.length },
    value: average,
    answer_value: average,
  };
  return {
    ...page,
    request: withPlayer
      ? { ...request, steps: [{ player_id: 4 }, { wl: "W" }] }
      : request,
    complete: true,
    has_more: false,
    drill: null,
    offset: 0,
    unit: "PPG",
    matched: sample,
    qualified: sample,
    notes: [],
    cutoff: "2026-04-12",
    group_count: 1,
    rows: [row],
  };
}
function pair() {
  return {
    ...answer(),
    counterpart: answer(true),
    differences: { pts: -4, primary: -4, ast: 20 / 3 - 11 / 2 },
  };
}
function response(result: GameResult = answer()) {
  return Response.json({ ok: true, result });
}
afterEach(() => {
  history.replaceState(null, "", "/");
  clearAnswers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("selects the supplied per-game column including full-precision samples and the signed opposite split", () => {
  const original = pair();
  rememberAnswer(page, original);
  const edited = cachedAnswer(assists, 25, original)!;
  expect(edited.unit).toBe("APG");
  expect(edited.request).toEqual({ ...request, metric: "ast" });
  expect(edited.rows[0]).toMatchObject({
    value: 20 / 3,
    answer_value: 20 / 3,
    game_ids: ["1", "2", "3"],
  });
  for (const sample of [
    edited.matched,
    edited.qualified,
    edited.rows[0].sample,
  ])
    expect(sample).toMatchObject({
      total: 20,
      average: 20 / 3,
      performances: 3,
    });
  expect(edited.counterpart?.rows[0]).toMatchObject({
    value: 5.5,
    sample: { average: 5.5, total: 11, performances: 2 },
  });
  expect(edited.counterpart?.request).toEqual({
    ...answer(true).request,
    metric: "ast",
  });
  expect(edited.differences?.primary).toBeCloseTo(7 / 6, 12);
  edited.rows[0].game_ids.pop();
  expect(cachedAnswer(page, 25)).toEqual(original);
  expect(original.rows[0].value).toBe(24);
});

it("does not infer rates, conditions, totals, incomplete lines, uncertainty or different samples", () => {
  const plain = pair();
  rememberAnswer(page, plain);
  for (const change of [
    { metric: "fg_pct", calculation: "rate" },
    { calculation: "total" },
    { rank: "desc" },
    { steps: [...request.steps].reverse() },
    { minimum: 5 },
    { season: "2024-25" },
    { player_ids: [5] },
    { group_by: ["player", "season"] },
  ] as Partial<GameRequest>[])
    expect(
      cachedAnswer(
        { ...assists, request: { ...assists.request, ...change } },
        25,
        plain,
      ),
    ).toBeUndefined();
  expect(
    cachedAnswer({ ...assists, generation: "other" }, 25, plain),
  ).toBeUndefined();
  expect(cachedAnswer({ ...page, drill: 0 }, 25)).toBeUndefined();
  expect(cachedAnswer(page, 50)).toBeUndefined();
  for (const alter of [
    (r: GameResult) => {
      r.complete = false;
    },
    (r: GameResult) => {
      r.membership_complete = false;
    },
    (r: GameResult) => {
      r.counterpart!.complete = false;
    },
    (r: GameResult) => {
      r.counterpart!.cutoff = "2026-01-02";
    },
    (r: GameResult) => {
      r.qualified = { ...r.qualified, performances: 4 };
    },
    (r: GameResult) => {
      r.rows[0].game_ids.pop();
    },
    (r: GameResult) => {
      r.notes = ["A material qualification"];
    },
    (r: GameResult) => {
      delete r.differences?.ast;
    },
    (r: GameResult) => {
      delete r.counterpart!.rows[0].line?.ast;
    },
  ]) {
    clearAnswers();
    const source = pair();
    alter(source);
    rememberAnswer(page, source);
    expect(cachedAnswer(assists, 25, source)).toBeUndefined();
  }
});
it("bounds re-use by time, capacity, page and type of request", () => {
  vi.useFakeTimers();
  rememberAnswer({ query: "This year" }, answer());
  expect(cachedAnswer(page, 25)).toBeUndefined();
  rememberAnswer(page, answer());
  expect(cachedAnswer(page, 25)).toBeDefined();
  vi.advanceTimersByTime(90000);
  expect(cachedAnswer(page, 25)).toBeUndefined();
  rememberAnswer(page, answer());
  for (let i = 10; i < 18; i++) {
    const q = { ...request, player_ids: [i] };
    rememberAnswer({ ...page, request: q }, { ...answer(), request: q });
  }
  expect(cachedAnswer(page, 25)).toBeUndefined();
});

it("shares one POST, keeping the second reader live through cancellation and clearing settled reads", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(response())
    .mockResolvedValueOnce(response());
  vi.stubGlobal("fetch", fetch);
  const first = new AbortController(),
    second = new AbortController();
  const a = runSearch(page, first.signal),
    b = runSearch(page, second.signal);
  first.abort();
  await expect(a).rejects.toMatchObject({ name: "AbortError" });
  await expect(b).resolves.toMatchObject({ generation });
  expect(fetch).toHaveBeenCalledOnce();
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(false);
  await runSearch(page, second.signal);
  expect(fetch).toHaveBeenCalledTimes(2);
});
it("never replays on a generation change, even if an older read returns late", async () => {
  let finish!: (r: Response) => void;
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(response())
    .mockImplementationOnce(
      () =>
        new Promise<Response>((done) => {
          finish = done;
        }),
    )
    .mockResolvedValueOnce(
      Response.json({
        active_generation: "cache-test-b",
        seasons: [],
        status: "fresh",
      }),
    );
  vi.stubGlobal("fetch", fetch);
  const signal = new AbortController().signal;
  await runSearch(page, signal);
  const late = runSearch(page, signal);
  await fetchFreshness({ signal, verify: true });
  expect(cachedAnswer(page, 25)).toBeUndefined();
  finish(response());
  await expect(late).rejects.toMatchObject({ code: "generation_changed" });
  expect(cachedAnswer(page, 25)).toBeUndefined();
});
it("rechecks the active generation for Saved, reruns changed data and never substitutes a relative question", async () => {
  const api = vi
    .fn()
    .mockResolvedValueOnce(response())
    .mockResolvedValueOnce(
      Response.json({
        active_generation: generation,
        seasons: [],
        status: "stale",
      }),
    )
    .mockResolvedValueOnce(
      Response.json({
        active_generation: "cache-test-c",
        seasons: [],
        status: "fresh",
      }),
    )
    .mockResolvedValueOnce(
      response({ ...answer(), generation: "cache-test-c" }),
    )
    .mockResolvedValueOnce(
      response({ ...answer(), generation: "cache-test-c" }),
    );
  vi.stubGlobal("fetch", api);
  const { result } = renderHook(() => useSearch({ restore: vi.fn() }));
  await act(() => result.current.search({ request }));
  await act(() => result.current.search({ request }, "saved"));
  expect(api.mock.calls[1][1].cache).toBe("no-store");
  expect(result.current.current?.generation).toBe(generation);
  await act(() => result.current.search({ request }, "saved"));
  expect(result.current.current?.generation).toBe("cache-test-c");
  await act(() => result.current.search({ query: "This season" }));
  expect(api.mock.calls.map((call) => call[0])).toEqual([
    "/structured-query",
    "/freshness",
    "/freshness",
    "/structured-query",
    "/query",
  ]);
});
it("deduplicates season directories, expires them, and clears answers and rosters on a 409", async () => {
  vi.useFakeTimers();
  const names = () => Response.json({ players: [], teams: [], generation });
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(response())
    .mockResolvedValueOnce(names())
    .mockResolvedValueOnce(names())
    .mockResolvedValueOnce(
      Response.json(
        { error: "generation_changed", detail: "New data." },
        { status: 409 },
      ),
    )
    .mockResolvedValueOnce(names());
  vi.stubGlobal("fetch", fetch);
  const signal = new AbortController().signal;
  const directory = () => seasonIdentities("2025-26", "Regular Season");
  await runSearch(page, signal);
  await Promise.all([directory(), directory()]);
  expect(fetch).toHaveBeenCalledTimes(2);
  vi.advanceTimersByTime(120000);
  await directory();
  expect(fetch).toHaveBeenCalledTimes(3);
  rememberAnswer(page, answer());
  await expect(runSearch(page, signal)).rejects.toMatchObject({
    code: "generation_changed",
  });
  expect(cachedAnswer(page, 25)).toBeUndefined();
  await directory();
  expect(fetch).toHaveBeenCalledTimes(5);
});

it("reselects verified columns after English without replaying English or extending the original lifetime", () => {
  vi.useFakeTimers();
  const original = pair();
  original.note_info = [{ code: "default_regular" }];
  original.notes = ["Regular season by default."];
  const english = { query: "This season in wins" };
  rememberAnswer(english, original);
  expect(cachedAnswer(english, 25)).toBeUndefined();
  expect(cachedAnswer(page, 25)).toBeUndefined();
  vi.advanceTimersByTime(60000);
  const selected = cachedAnswer(assists, 25, original)!;
  expect(selected.notes).toEqual([]);
  expect(original.notes).toEqual(["Regular season by default."]);
  expect(selected.rows[0].value).toBe(20 / 3);
  const points = cachedAnswer(page, 25, selected)!;
  expect(points.rows[0].value).toBe(24);
  expect(points.differences?.primary).toBe(-4);
  expect(
    cachedAnswer(
      { ...assists, request: { ...assists.request, steps: [] } },
      25,
      points,
    ),
  ).toBeUndefined();
  vi.advanceTimersByTime(30000);
  expect(cachedAnswer(assists, 25, points)).toBeUndefined();
});

it("never projects through another interpretation note or a cleared answer", () => {
  const source = pair();
  source.note_info = [{ code: "default_regular" }, null];
  source.notes = [
    "Regular season by default.",
    "Only the verified games are shown.",
  ];
  rememberAnswer({ query: "points" }, source);
  expect(cachedAnswer(assists, 25, source)).toBeUndefined();
  source.notes = [];
  rememberAnswer({ query: "points" }, source);
  const projected = cachedAnswer(assists, 25, source)!;
  expect(projected).toBeDefined();
  clearAnswers();
  expect(cachedAnswer(page, 25, projected)).toBeUndefined();
});
