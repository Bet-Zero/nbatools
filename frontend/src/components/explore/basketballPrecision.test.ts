import { expect, it } from "vitest";
import type { GameResult, ResultRow } from "../../api/search";
import { valueText } from "../../lib/resultDisplay";
import { bounds, format } from "../../lib/studyDisplay";
import { newRequest } from "../../lib/search";
import { requestedColumns } from "./boardColumns";
import { display } from "./split";

const apg = 95 / 14,
  shooting = 287 / 599;
const row = {
  value: apg,
  values: { avg_ast: apg, fg_pct: shooting },
  sample: { performances: 14 },
} as ResultRow;
const game = {
  request: { ...newRequest(), calculation: "average", metric: "ast" },
  rows: [row],
} as GameResult;

it("uses the same basketball precision across a scalar, a requested line, a study and a chart", () => {
  const cols = requestedColumns({
    ...game,
    request: {
      ...game.request,
      analysis: {
        version: "1",
        measures: ["avg_ast", "fg_pct"],
        minimums: [],
        having: [],
        within: [],
      },
    },
  });
  expect([
    valueText(game, row),
    cols[0].show(row),
    display(apg, "ast"),
    format(apg, "AST/G", 2),
  ]).toEqual(Array(4).fill("6.8"));
  expect([
    cols[1].show(row),
    display(shooting, "fg_pct"),
    format(shooting, "fraction", 2),
  ]).toEqual(Array(3).fill("47.9%"));
  expect(cols.map((c) => c.get(row))).toEqual([apg, shooting]);
});

it("preserves tiny values, uncertainty, whole counts and special units", () => {
  expect(display(0.007, "blk")).not.toBe("0.0");
  expect(display(-0.0004, "plus_minus")).not.toMatch(/^-?0\.0$/);
  expect(bounds([0.42123, 0.42124], "fraction", 2)).toBe("42.123%–42.124%");
  expect(format(17, "games", 0)).toBe("17");
  expect(format(26.7331, "PTS/36 min", 3)).toBe("26.733");
  expect(format(0.01435, "relative change", 2)).toBe("1.44%");
});

it("rounds exact half-tenths on the original ratio across answers, tables, graphics and studies", () => {
  for (const [n, expected] of [
    [41 / 80, "51.3%"],
    [23 / 80, "28.8%"],
  ] as const) {
    expect(display(n, "fg_pct")).toBe(expected);
    expect(format(n, "fraction", 2)).toBe(expected);
  }
});
