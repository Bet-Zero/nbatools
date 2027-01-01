import { describe, it, expect } from "vitest";
import { byGame } from "./gameSeries";
import type { GameResult, ColumnId } from "../api/search";
import catalog from "../api/statLines.json";
function sampleByDate(key: ColumnId, named = true) {
  const { metric, calculation, unit } = catalog[key];
  const rate = calculation === "rate";
  const samples = [4, 8, 11].map((total, i) => {
    const date = "2025-11-1" + i;
    const shots = [6, 12, 12][i];
    const value = rate ? total / shots : total;
    return {
      player_id: 9,
      player_name: "North Park",
      group: { player: 9, game: "G" + i },
      game_ids: ["G" + i],
      value,
      ...(named
        ? {
            values: { [key]: value },
            rate_inputs: rate ? { [key]: [total, shots] } : {},
          }
        : {}),
      sample: {
        start_date: date,
        end_date: date,
        games: 1,
        performances: 1,
        players: 1,
        ...(rate
          ? {
              numerator: total,
              denominator: shots,
              totals: { fgm: total, fga: shots },
            }
          : { total, totals: { [metric]: total }, average: total }),
      },
    };
  });
  const qualified = {
    players: 1,
    performances: 3,
    games: 3,
    ...(rate
      ? { numerator: 23, denominator: 30, totals: { fgm: 23, fga: 30 } }
      : { total: 23, average: 23 / 3, totals: { [metric]: 23 } }),
  };
  const analysis = named
    ? { version: "1", measures: [key], within: [], minimums: [], having: [] }
    : undefined;
  return {
    request: {
      subject: "player",
      player_ids: [9],
      season: "2025-26",
      season_type: "Regular Season",
      group_by: ["player", "game"],
      metric,
      calculation,
      analysis,
      minimum: 1,
      steps: [],
    },
    unit,
    complete: true,
    qualified,
    matched: qualified,
    group_count: 3,
    rows: samples,
    has_more: false,
    offset: 0,
    generation: "pin",
    notes: [],
  } as unknown as GameResult;
}
describe("one requested stat per game", () => {
  it.each(["avg_ast", "total_pts", "fg_pct"] as const)(
    "binds %s to the actual game output and sample",
    (key) => {
      const named = sampleByDate(key),
        direct = sampleByDate(key, false);
      const a = byGame(named),
        b = byGame(direct);
      expect(b).toBeDefined();
      expect(a).toBeDefined();
      expect(named.rows.map(a!.raw)).toEqual(direct.rows.map(b!.raw));
      named.rows[0].values![key] = 50;
      expect(byGame(named)).toBeUndefined();
    },
  );
  it("checks the credited makes and attempts", () => {
    const r = sampleByDate("fg_pct");
    r.rows[0].rate_inputs!.fg_pct = [8, 12];
    expect(byGame(r)).toBeUndefined();
  });
  it("keeps analysis qualifiers and missing requested outputs outside the plain date path", () => {
    for (const fields of [
      { measures: ["avg_ast", "avg_pts"] },
      { having: [{ column: "avg_ast", op: "gt", value: 3 }] },
      { rank_by: "avg_ast" },
      { minimums: [{ by: ["player"], stat: "games", minimum: 3 }] },
    ]) {
      const r = sampleByDate("avg_ast");
      Object.assign(r.request.analysis!, fields);
      expect(byGame(r)).toBeUndefined();
    }
  });
});

it("identifies a pooled, scalar percentage even when the request calls it an average", () => {
  const r = sampleByDate("fg_pct", false);
  r.request.calculation = "average";
  expect(byGame(r)).toMatchObject({ shooting: true, calculation: "rate" });
});
it("keeps a zero-attempt appearance separate from a verified zero shooting percentage", () => {
  const r = sampleByDate("fg_pct"),
    first = r.rows[0],
    second = r.rows[1];
  for (const row of [first, second]) {
    const shots = row === first ? 0 : 12;
    row.value = row.values!.fg_pct = shots ? 0 : null;
    Object.assign(row.sample, {
      numerator: 0,
      denominator: shots,
      totals: { fgm: 0, fga: shots },
    });
    row.rate_inputs!.fg_pct = [0, shots];
  }
  Object.assign(r.qualified, {
    numerator: 11,
    denominator: 24,
    totals: { fgm: 11, fga: 24 },
  });
  const series = byGame(r);
  expect(series?.raw(first)).toBeNull();
  expect(series?.raw(second)).toBe(0);
  first.missing = ["fg_pct"];
  expect(byGame(r)).toBeUndefined();
});
