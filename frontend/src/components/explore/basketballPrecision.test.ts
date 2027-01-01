import { displayGap } from "../../lib/quantities";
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

it.each([
  ["PPG", 4.02, "+4.0"],
  ["PPG", -0.003, "−<0.01"],
  ["APG", 65 / 35, "+1.9"],
  ["RPG", -0.04, "−0.04"],
  ["OREB/G", 1.25, "+1.3"],
  ["MPG", 0, "Tie"],
] as const)("uses the unrounded %s gap of %s", (unit, delta, expected) => {
  expect(displayGap("average", delta, unit).signed).toBe(expected);
});
it("shares a signed point difference, including a nonzero gap below 0.01", () => {
  expect(displayGap("fraction", -0.1, "FG%")).toMatchObject({
    unit: "percentage points",
    signed: "−10.0",
  });
  expect(displayGap("fraction", -0.00004, "FG%")).toMatchObject({
    unit: "percentage points",
    magnitude: "less than 0.01",
    signed: "−<0.01",
  });
});

it("preserves tiny values, uncertainty, whole counts and special units", () => {
  expect(display(0.007, "blk")).not.toBe("0.0");
  expect(display(-0.0004, "plus_minus")).not.toMatch(/^-?0\.0$/);
  expect(bounds([0.42123, 0.42124], "fraction", 2)).toBe("42.123%–42.124%");
  expect(format(17, "games", 0)).toBe("17");
  expect(format(114 / 33, "REB/half", 2)).toBe("3.5");
  expect(format(26.7331, "PTS/36 min", 3)).toBe("26.7");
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

it("keeps fractions, percentage points and relative changes on their own scales", () => {
  expect(displayGap("fraction", 41 / 80, "FG%")).toMatchObject({
    signed: "+51.3",
    unit: "percentage points",
  });
  expect(displayGap("points", -2.35, "Gap")).toMatchObject({
    signed: "−2.4",
    unit: "percentage points",
  });
  expect(displayGap("relative", -0.0235, "Change")).toMatchObject({
    signed: "−2.35",
    unit: "%",
  });
  expect(format(0.0003, "percentage points", 2)).toBe("<0.01 pp");
  expect(format(25.849981153411232, "PTS/36 min", 3)).toBe("25.8");
  expect(format(0.718055, "PTS/min", 4)).toBe("0.7181");
});

it("adds just enough digits to distinguish a provisional interval without binary noise", () => {
  expect(bounds([25 / 6, 271 / 65], "REB/G", 2)).toBe("4.167–4.169");
  expect(bounds([38 / 113, 109 / 324], "fraction", 2)).toBe("33.63%–33.64%");
  expect(bounds([0.517260011, 0.517260012], "fraction", 2)).toBe(
    "51.7260011%–51.7260012%",
  );
  expect(bounds(["2025-11-30", "2025-12-12"], "date", 0)).toBe(
    "Nov 30 – Dec 12, 2025",
  );
});

it("only illustrates verified differences whose headline rounding would mislead", () => {
  const raw: [number, number] = [26.234782608695653, 26.25];
  const delta = raw[0] - raw[1];
  const demo = (d: number, pair: [number, number]) =>
    displayGap("average", d, "PPG", "26.2", "26.3", undefined, pair);
  expect(demo(delta, raw)).toMatchObject({
    delta,
    signed: "−0.02",
    math: { high: "26.25", low: "26.23" },
  });
  expect(demo(-delta, raw).math).toBeUndefined();
  expect(demo(-0.018, raw).math).toBeUndefined();
  expect(demo(delta, [26.2, 26.3]).math).toBeUndefined();
  expect(demo(delta, [26.235, Number.NaN]).math).toBeUndefined();
  expect(
    displayGap("average", -0.1, "PPG", "26.2", "26.3", undefined, [26.2, 26.3])
      .math,
  ).toBeUndefined();
  expect(
    displayGap("average", delta, "PPG", "26.2", "26.3").math,
  ).toBeUndefined();
  expect(
    displayGap(
      "ratio",
      503 / 175 - 634 / 236,
      "AST/TOV",
      "2.87",
      "2.69",
      undefined,
      [503 / 175, 634 / 236],
    ).math,
  ).toMatchObject({ high: "2.874", low: "2.686" });
});

it("uses only the original matching box credits in a worked ratio gap", () => {
  const raw = [7 / 15, 8 / 15] as const;
  const math = (inputs: readonly number[]) =>
    displayGap("ratio", raw[0] - raw[1], "STL/PF", "0.47", "0.53", 2, raw, [
      inputs,
      [8, 15],
    ]).math;
  expect(math([7, 15])).toEqual({ label: "STL/PF", high: "8/15", low: "7/15" });
  for (const pair of [[7, 0], [8, 15], [0.7, 1.5], [7, 15, 2], []])
    expect(math(pair)).toMatchObject({ high: "0.533", low: "0.467" });
});

it.each([
  [461 / 70, 150 / 38, "6.6", "3.9", "6.586", "3.947"],
  [130 / 23, 79 / 17, "5.7", "4.6", "5.652", "4.647"],
  [-150 / 38, -461 / 70, "−3.9", "−6.6", "(−3.947)", "(−6.586)"],
] as const)(
  "does not explain a rounding gap with digits that contradict either shown operand (%s)",
  (a, b, left, right, high, low) => {
    for (const [l, r, x, y] of [
      [a, b, left, right],
      [b, a, right, left],
    ] as const) {
      expect(
        displayGap("average", l - r, "metric", x, y, undefined, [l, r]).math,
      ).toEqual({ high, low, label: "metric" });
    }
  },
);

it("omits a worked example when none of the short forms reproduces both displayed values", () => {
  const a = 6.58591,
    b = 3.94998;
  expect(
    displayGap("average", a - b, "APG", "6.6", "3.9", undefined, [a, b]),
  ).toMatchObject({ rounding: true, math: undefined });
});
