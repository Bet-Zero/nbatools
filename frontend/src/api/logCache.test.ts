import { afterEach, expect, it, vi } from "vitest";
import type { Game, GameRequest, GameResult, ResultRow } from "./search";
import { clearGameLogs, matchingLog, rememberLog } from "./logCache";
import { cachedIdentities, runSearch, seasonIdentities } from "./client";
import { loadGames, logReader } from "../components/explore/logs";

const request: GameRequest = {
  subject: "player",
  player_ids: [3],
  season: "2025-26",
  season_type: "Regular Season",
  steps: [{ player_id: 12, state: "without" }, { wl: "W" }],
  metric: "pts",
  calculation: "total",
  group_by: "player",
  minimum: 1,
  rank: null,
};
const row: ResultRow = {
  player_id: 3,
  player_name: "Test Player",
  venue: null,
  rank: null,
  tied: null,
  game_ids: ["0022500008", "0022500001"],
  sample: {
    performances: 2,
    players: 1,
    total: 42,
    average: 21,
    start_date: "2025-10-21",
    end_date: "2025-10-24",
  },
  group: { player: 3 },
  value: 42,
};
const result: GameResult = {
  generation: "current",
  cutoff: "2026-04-12",
  request,
  rows: [row],
  complete: true,
  group_count: 1,
  offset: 0,
  drill: null,
  page_size: 25,
  matched: row.sample,
  qualified: row.sample,
  has_more: false,
  unit: "PTS",
  notes: [],
};
const games: Game[] = row.game_ids.map((game_id, i) => ({
  game_id,
  game_date: i ? "2025-10-21" : "2025-10-24",
  team_id: 1,
  opponent_team_id: 2,
  team_abbr: "PHI",
  opponent_team_abbr: "BOS",
  wl: "W",
  venue: "home",
  player_id: 3,
  pts: i ? 12 : 30,
  ast: i ? 5 : 6,
  reb: i ? 8 : 2,
  stats: {
    season: "2025-26",
    pts: i ? 12 : 30,
    ast: i ? 5 : 6,
    reb: i ? 8 : 2,
  },
}));
const edit = (change: Partial<GameRequest>) => ({
  ...result,
  request: { ...request, ...change },
});

const otherGames = games.map((g, i) => ({
  ...g,
  game_id: i ? "0022500020" : "0022500031",
}));
const otherRow = { ...row, game_ids: otherGames.map((g) => g.game_id) };
const companion = {
  ...edit({ steps: [{ player_id: 12 }, { wl: "W" }] }),
  rows: [otherRow],
};
const parent = { ...result, counterpart: companion };
const first = { result: parent, row, label: "Without", drill: 0 };
const second = { result: companion, row: otherRow, label: "With", drill: 0 };
const paired = {
  ...result,
  page_size: 50,
  drill: 0,
  rows: [{ ...row, value: games }],
  counterpart: {
    ...companion,
    page_size: 48,
    drill: 0,
    rows: [{ ...otherRow, value: otherGames }],
  },
};

it("shares a single bounded page for rapid taps and checks the reversed order", async () => {
  const api = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ ok: true, result: paired }));
  vi.stubGlobal("fetch", api);
  const read = logReader(parent);
  const signal = new AbortController().signal;
  const records = await Promise.all([
    read(first, signal),
    read(second, signal),
  ]);
  expect(records).toEqual([games, otherGames]);
  expect(JSON.parse(api.mock.calls[0][1].body)).toEqual({
    request,
    drill: 0,
    offset: 0,
    generation: "current",
    page_size: 50,
    pair_logs: true,
  });
  expect(api).toHaveBeenCalledOnce();
  clearGameLogs();
  api.mockResolvedValueOnce(
    Response.json({
      ok: true,
      result: {
        ...paired.counterpart,
        page_size: 50,
        counterpart: { ...paired, page_size: 48, counterpart: undefined },
      },
    }),
  );
  expect(await read(second, signal)).toEqual(otherGames);
  expect(await read(first, signal)).toEqual(games);
  expect(api).toHaveBeenCalledTimes(2);
});

it("cancels only the dismissed reader and aborts the fetch when all readers leave", async () => {
  for (const cancelBoth of [false, true]) {
    clearGameLogs();
    const api = vi
      .fn()
      .mockResolvedValueOnce(Response.json({ ok: true, result: paired }));
    vi.stubGlobal("fetch", api);
    const read = logReader(parent);
    const a = new AbortController(),
      b = new AbortController();
    const firstLog = read(first, a.signal);
    const secondLog = read(second, b.signal);
    const shared = api.mock.calls[0][1].signal;
    a.abort();
    expect(shared.aborted).toBe(false);
    if (cancelBoth) b.abort();
    expect(shared.aborted).toBe(cancelBoth);
    const [x, y] = await Promise.allSettled([firstLog, secondLog]);
    expect(x.status).toBe("rejected");
    if (cancelBoth) {
      expect(y.status).toBe("rejected");
      expect(matchingLog(companion, otherRow)).toBeUndefined();
    } else expect(y).toEqual({ status: "fulfilled", value: otherGames });
    expect(api).toHaveBeenCalledOnce();
  }
});

it("never pairs a withdrawn, shifted, incomplete or unrelated second sample", async () => {
  for (const change of [
    { generation: "different" },
    { cutoff: "2026-01-03" },
    { page_size: 49 },
    { has_more: true },
    { request },
    { complete: false },
    { drill: 1 },
    { offset: 1 },
    { rows: [{ ...row, value: games }] },
    { rows: [{ ...otherRow, value: otherGames.slice(1) }] },
    { rows: [{ ...otherRow, value: otherGames.slice().reverse() }] },
  ]) {
    const api = vi.fn().mockResolvedValueOnce(
      Response.json({
        ok: true,
        result: {
          ...paired,
          counterpart: { ...paired.counterpart, ...change },
        },
      }),
    );
    vi.stubGlobal("fetch", api);
    const read = logReader(parent);
    const signal = new AbortController().signal;
    const outcomes = await Promise.allSettled([
      read(first, signal),
      read(second, signal),
    ]);
    expect(outcomes.map((x) => x.status)).toEqual(["rejected", "rejected"]);
    expect(api).toHaveBeenCalledOnce();
    expect(matchingLog(result, row)).toBeUndefined();
    expect(matchingLog(companion, otherRow)).toBeUndefined();
  }
});
afterEach(() => {
  clearGameLogs();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
it("reuses only complete game evidence across measures, preserving the new answer and cancellation", async () => {
  const api = vi.fn();
  vi.stubGlobal("fetch", api);
  rememberLog(result, row, games);
  const apg = edit({ metric: "ast", calculation: "average" });
  const sample = {
    row: { ...row, value: 5.5 },
    result: apg,
    drill: 0,
    label: "Without",
  };
  const reused = await loadGames(sample, new AbortController().signal);
  expect(reused.map((g) => g.ast)).toEqual([6, 5]);
  expect(sample.row.value).toBe(5.5);
  reused[0].stats!.reb = -1;
  const mixed = edit({
    analysis: {
      version: "1",
      measures: ["total_pts", "avg_ast", "avg_reb"],
      minimums: [],
      having: [],
      within: [],
    },
  });
  expect(matchingLog(mixed, row)).toEqual(games);
  expect(
    matchingLog(edit({ metric: "fta_rate", calculation: "rate" }), row),
  ).toBeUndefined();
  await expect(loadGames(sample, AbortSignal.abort())).rejects.toMatchObject({
    name: "AbortError",
  });
  expect(api).not.toHaveBeenCalled();
});

it("never carries over a changed scope, participant, ordering, qualification or uncertain sample", () => {
  rememberLog(result, row, games);
  for (const other of [
    { ...result, cutoff: "2026-03-01" },
    { ...result, generation: "updated" },
    { ...result, complete: false },
    { ...result, membership_complete: false },
    edit({ player_ids: [7] }),
    edit({ start_date: "2025-12-01" }),
    edit({ steps: request.steps.slice().reverse() }),
    edit({ steps: [{ player_id: 22, state: "without" }, { wl: "W" }] }),
    edit({ season_type: "Playoffs" }),
    edit({ min_attempts: 1 }),
    edit({ metric: "minutes" }),
    edit({ metric: "usg_pct", calculation: "rate" }),
    edit({ period: "Q1" }),
    edit({ rank: "desc" }),
  ])
    expect(matchingLog(other, row)).toBeUndefined();
  for (const other of [
    { ...row, player_id: 4 },
    { ...row, game_ids: row.game_ids.slice().reverse() },
    { ...row, game_ids: row.game_ids.slice(1) },
    { ...row, group: { player: 3, venue: "away" } },
  ])
    expect(matchingLog(result, other)).toBeUndefined();
  clearGameLogs();
  for (const invalid of [
    games.slice(1),
    games.slice().reverse(),
    [games[0], games[0]],
    games.map((g) => ({ ...g, player_id: 4 })),
    games.map((g) => ({ ...g, stats: undefined })),
  ]) {
    rememberLog(result, row, invalid);
    expect(matchingLog(result, row)).toBeUndefined();
  }
});

it("bounds reuse by age and number of samples", () => {
  vi.useFakeTimers();
  rememberLog(result, row, games);
  vi.advanceTimersByTime(5 * 60_000);
  expect(matchingLog(result, row)).toBeUndefined();
  rememberLog(result, row, games);
  for (let i = 1; i <= 6; i++)
    rememberLog(edit({ start_date: "2026-01-0" + i }), row, games);
  expect(matchingLog(result, row)).toBeUndefined();
  expect(matchingLog(edit({ start_date: "2026-01-06" }), row)).toEqual(games);
});

it("drops verified evidence and identity lookups on a refresh boundary", async () => {
  const names = (generation: string) =>
    Response.json({ generation, teams: [], players: [] });
  const api = vi
    .fn()
    .mockResolvedValueOnce(names("current"))
    .mockResolvedValueOnce(
      Response.json({ error: "generation_changed" }, { status: 409 }),
    )
    .mockResolvedValueOnce(names("updated"));
  vi.stubGlobal("fetch", api);
  rememberLog(result, row, games);
  const directory = () => seasonIdentities(request.season, request.season_type);
  const cache = () => cachedIdentities(request.season, request.season_type);
  expect(cache()).toBeUndefined();
  const pending = directory();
  expect(cache()).toBe(pending);
  await Promise.all([pending, directory()]);
  expect((await cache())?.generation).toBe("current");
  expect(cachedIdentities(request.season, "Playoffs")).toBeUndefined();
  expect(api).toHaveBeenCalledOnce();
  await expect(
    runSearch({ request, generation: "current" }, new AbortController().signal),
  ).rejects.toMatchObject({ code: "generation_changed" });
  expect(matchingLog(result, row)).toBeUndefined();
  expect(cache()).toBeUndefined();
  expect((await directory()).generation).toBe("updated");
  expect(api).toHaveBeenCalledTimes(3);
});

it("reuses a one-item grouping only with its own exact request shape and sample", () => {
  const listed = edit({ group_by: ["player"] });
  clearGameLogs();
  rememberLog(listed, row, games);
  expect(
    matchingLog(edit({ group_by: ["player"], metric: "reb" }), row),
  ).toEqual(games);
  expect(matchingLog(edit({ group_by: "player" }), row)).toBeUndefined();
  expect(
    matchingLog(edit({ group_by: ["player", "season"] }), row),
  ).toBeUndefined();
});
