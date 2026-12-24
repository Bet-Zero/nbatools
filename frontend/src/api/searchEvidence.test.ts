import { it, vi, expect, afterEach } from "vitest";
import { newRequest } from "../lib/search";
import { runSearch } from "./client";

const request = {
  ...newRequest(),
  rank: null,
  season: "2025-26",
  player_ids: [1],
  steps: [{ player_id: 2 }],
};
const sample = { performances: 2, players: 1, games: 2, wins: 1, losses: 1 };
const data = {
  request,
  generation: "example",
  cutoff: "2026-04-12",
  offset: 0,
  drill: null,
  page_size: 20,
  has_more: false,
  unit: "PPG",
  matched: sample,
  qualified: sample,
  group_count: 1,
  notes: [],
  rows: [
    {
      player_id: 1,
      value: 3,
      sample,
      game_ids: ["001", "002"],
      line: { pts: 3 },
    },
  ],
};
const counterpart = {
  ...data,
  request: { ...request, steps: [{ player_id: 2, state: "without" }] },
  rows: [{ ...data.rows[0], game_ids: ["003", "004"] }],
};
const read = (result: unknown) => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ ok: true, result })),
  );
  return runSearch({ query: "Split" }, new AbortController().signal);
};
afterEach(() => {
  vi.unstubAllGlobals();
});
it("accepts opposite presence on a shared version, date and definition", async () => {
  await expect(read({ ...data, counterpart })).resolves.toHaveProperty(
    "counterpart",
  );
});
it("keeps the signed comparison attached to the two requested IDs", async () => {
  const pair = {
    ...data,
    group_count: 2,
    request: { ...request, player_ids: [1, 2], steps: [] },
    rows: [{ ...data.rows[0], player_id: 2 }, data.rows[0]],
    comparison: {
      first: 1,
      second: 2,
      differences: { primary: 0 },
      relative: { primary: 0 },
    },
  };
  await expect(read(pair)).resolves.toHaveProperty("comparison");
  await expect(
    read({ ...pair, comparison: { ...pair.comparison, first: 2, second: 1 } }),
  ).rejects.toThrow();
  await expect(
    read({ ...pair, rows: [data.rows[0], data.rows[0]] }),
  ).rejects.toThrow();
});
it.each([
  { generation: "new" },
  { cutoff: "2026-01-05" },
  { request },
  { request: { ...counterpart.request, player_ids: [9] } },
  {
    request: {
      ...counterpart.request,
      steps: [{ player_id: 2, side: "opponent", state: "without" }],
    },
  },
  { rows: [{ ...data.rows[0], line: { pts: "None" } }] },
  { counterpart },
])("refuses unrelated split evidence %o", async (patch) => {
  await expect(
    read({ ...data, counterpart: { ...counterpart, ...patch } }),
  ).rejects.toMatchObject({ code: "invalid_response" });
});
it("checks reciprocal cells before accepting matrix rows", async () => {
  const q = {
    ...newRequest(),
    rank: null,
    team_ids: [1, 2],
    group_by: "team",
    subject: "team",
    metric: "win_pct",
    calculation: "record",
    matchup: { kind: "matrix" },
  };
  const cell = { team: 1, opponent: 2, wins: 2, losses: 0, unknown: 0 };
  const grid = {
    ...data,
    request: q,
    group_count: 2,
    rows: [1, 2].map((team_id) => ({
      ...data.rows[0],
      team_id,
      player_id: null,
    })),
    matchup: {
      eligible: 2,
      finals: 2,
      unresolved: 0,
      cells: [cell, { ...cell, team: 2, opponent: 1, wins: 0, losses: 2 }],
    },
  };
  await expect(read(grid)).resolves.toHaveProperty("matchup");
  grid.matchup.cells[1].wins = 1;
  await expect(read(grid)).rejects.toMatchObject({ code: "invalid_response" });
});
