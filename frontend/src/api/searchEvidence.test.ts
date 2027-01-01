import { validSubjects } from "./searchEvidence";
import { ranking } from "../test/rankSamples";
import { it, vi, expect, afterEach } from "vitest";
import { newRequest } from "../lib/search";
import { runSearch } from "./client";

it("rejects missing study keys without throwing or attaching a label", () => {
  const [, result] = ranking();
  expect(validSubjects(result)).toBe(true);
  Reflect.deleteProperty(result.rows[0], "keys");
  expect(validSubjects(result)).toBe(false);
});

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

it.each([
  { player_id: 3 },
  { player_id: 1, group: { player: 3 } },
  { player_id: 3, group: { player: 1 } },
])("rejects a foreign subject on a one-sided sample %j", async (change) => {
  await expect(
    read({ ...data, rows: [{ ...data.rows[0], ...change }] }),
  ).rejects.toMatchObject({ code: "invalid_response" });
});

it("rejects the same player game on opposite presence sides even on shortened logs", async () => {
  const r = {
    ...data,
    request: { ...request, steps: [], split_by_player: 2 },
    rows: ["with", "without"].map((presence, i) => ({
      ...data.rows[0],
      group: { presence, player: 1 },
      game_ids: [String(i + 5)],
    })),
    group_count: 2,
  };
  await expect(read(r)).resolves.toBeDefined();
  r.rows[1].game_ids = ["5"];
  await expect(read(r)).rejects.toThrow();
});
it("rejects a substitution in the returned name directory for the requested player", async () => {
  const r = {
    ...data,
    rows: [{ ...data.rows[0], player_name: "West Oak" }],
    identities: {
      players: [
        { id: 1, name: "West Oak" },
        { id: 2, name: "East Bay" },
      ],
      teams: [],
    },
  };
  await expect(read(r)).resolves.toBeDefined();
  r.rows[0].player_name = "East Bay";
  await expect(read(r)).rejects.toThrow();
});

it("accepts the original scalar or a consistent mirror and declines a competing answer before reuse", async () => {
  const scalar = (answer_value: number | null) =>
    read({ ...data, rows: [{ ...data.rows[0], answer_value }] });
  await expect(scalar(3)).resolves.toHaveProperty("rows");
  for (const other of [0, null, 999])
    await expect(scalar(other)).rejects.toMatchObject({
      code: "invalid_response",
    });
});
it("does not turn malformed completeness flags or a contradictory proof into verified standings", async () => {
  const row = { ...data.rows[0], rank: 1, tied: 1 };
  const proof = {
    membership_complete: true,
    eligibility_complete: true,
    position_complete: true,
    ties_complete: true,
    verified_rank: 1,
    verified_tied: 1,
    uncertain_measures: [],
    value_ranges: {},
  };
  const answer = (e: object, top: object = {}) =>
    read({ ...data, ...top, rows: [{ ...row, evidence: { ...proof, ...e } }] });
  await expect(answer({})).resolves.toHaveProperty("rows");
  for (const e of [
    { membership_complete: "false" },
    { eligibility_complete: null },
    { ties_complete: "true" },
    { position_complete: 1 },
    { sample_complete: 0 },
    { verified_rank: 2 },
    { verified_tied: 2 },
    { rank_range: [2, 1] },
  ])
    await expect(answer(e)).rejects.toMatchObject({ code: "invalid_response" });
  for (const fields of [
    { membership_complete: "false" },
    { complete: 1 },
    { additional_possible_groups: -2 },
  ])
    await expect(answer({}, fields)).rejects.toMatchObject({
      code: "invalid_response",
    });
});

it("accepts numeric study subjects and explicit totals, never a name or a string ID in place of the requested player", () => {
  const [, r] = ranking();
  const id = r.rows[0].keys.player;
  expect(id).toBeTypeOf("number");
  for (const key of [String(id), "Rookie", -1, 1.5, 0, "All", id]) {
    r.rows[0].keys.player = key;
    expect(validSubjects(r), String(key)).toBe(key === "All" || key === id);
  }
});

it("requires compatible player credit, population and game counts for an ordinary personal average", async () => {
  const wire = (overrides: object = {}) =>
    read({
      ...data,
      rows: [
        {
          ...data.rows[0],
          sample: {
            ...sample,
            total: 6,
            average: 3,
            totals: { pts: 6 },
            ...overrides,
          },
        },
      ],
    });
  await expect(wire()).resolves.toHaveProperty("rows");
  for (const bad of [
    { performances: 20 },
    { games: 8 },
    { total: 21 },
    { average: 30 },
    { totals: { pts: 5 } },
    { games: 8, performances: 8, total: 24, totals: { pts: 24 } },
  ])
    await expect(wire(bad)).rejects.toMatchObject({ code: "invalid_response" });
});
