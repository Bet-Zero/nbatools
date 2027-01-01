import { expect, it } from "vitest";
import type { GameRequest, GameResult, ResultRow } from "../api/search";
import type { GameStage, StudyResult, StudyRow } from "../api/study";
import { newRequest } from "./search";
import { shootingRank } from "./shooting";

function board(changes: Partial<GameRequest> = {}) {
  return {
    request: {
      ...newRequest(),
      rank: "desc",
      calculation: "rate",
      metric: "fg_pct",
      ...changes,
    },
  } as GameResult;
}

const shots = {
  sample: { numerator: 5, denominator: 6, performances: 7 },
} as ResultRow;

it("separates games played from shooting volume and distinguishes a missing denominator from zero", () => {
  const rank = shootingRank(board({ minimum: 5 }))!;
  expect(rank.absence).toBe("No minimum attempts for FG%");
  expect(rank.inputs(shots)).toEqual({
    basis: "5 of 6 attempts",
    volume: "6 FGA",
  });
  expect(
    rank.inputs({
      ...shots,
      sample: { ...shots.sample, numerator: 0, denominator: 0 },
    }).basis,
  ).toBe("No attempts");
  expect(
    rank.inputs({
      ...shots,
      sample: { ...shots.sample, numerator: null, denominator: null },
    }).basis,
  ).toBe("Attempts unavailable");
  expect(shootingRank(board({ min_attempts: 400 }))).toMatchObject({
    absence: "",
    minimum: "Min. 400 attempts",
  });
  expect(shootingRank(board({ rank: null }))).toBeUndefined();
  expect(shootingRank(board({ metric: "win_pct" }))).toBeUndefined();
  expect(shootingRank({ ...board(), drill: 0 })).toBeUndefined();
});

it("uses the ranking metric and the right minimum when a line includes several measures", () => {
  const analysis: NonNullable<GameRequest["analysis"]> = {
    version: "1",
    measures: ["avg_pts", "fg_pct", "fg3_pct"],
    rank_by: "fg3_pct",
    minimums: [
      { minimum: 20, stat: "games", by: ["player"] },
      { minimum: 100, stat: "fga", by: ["player"] },
    ],
    having: [],
    within: [],
  };
  const rank = shootingRank(board({ analysis }))!;
  expect(rank.absence).toBe("No minimum attempts for 3P%");
  expect(
    rank.inputs({
      ...shots,
      rate_inputs: { fg_pct: [45, 100], fg3_pct: [1, 1] },
    }),
  ).toEqual({ basis: "1 of 1 attempt", volume: "1 3PA" });
  analysis.minimums.push({
    minimum: 50,
    stat: "fg3a",
    by: ["player", "season"],
  });
  expect(shootingRank(board({ analysis }))).toMatchObject({
    absence: "",
    minimum: "Minimum 50 three-point attempts per player per season",
  });
  analysis.minimums = [];
  analysis.having = [{ column: "total_fg3a", op: "ge", value: 75 }];
  expect(shootingRank(board({ analysis }))?.absence).toBe("");
  analysis.rank_by = "avg_pts";
  expect(shootingRank(board({ analysis }))).toBeUndefined();
});

it("does not present uncertain attempts as an exact pair", () => {
  const rank = shootingRank(board({ metric: "ft_pct" }))!;
  const row: ResultRow = {
    ...shots,
    rate_inputs: { ft_pct: [2, 3] },
    evidence: {
      sample_complete: false,
      eligibility_complete: true,
      membership_complete: true,
      position_complete: false,
      ties_complete: false,
      verified_rank: 1,
      verified_tied: 1,
      rank_range: [1, 3],
      value_ranges: {},
      uncertain_measures: ["ft_pct"],
      rate_ranges: {
        ft_pct: [
          [2, 3],
          [3, 4],
        ],
      },
    },
  };
  expect(rank.inputs(row)).toEqual({
    basis: "2–3 of 3–4 attempts",
    volume: "3–4 FTA",
  });
  delete row.evidence!.rate_ranges;
  expect(rank.inputs(row).volume).toBe("Attempts unavailable");
});

it("labels weighting and uses actual shooting counts for true shooting, even with no free throws", () => {
  const row = {
    ...shots,
    sample: {
      ...shots.sample,
      numerator: 11,
      denominator: 12,
      totals: { fga: 6, fta: 0 },
    },
  };
  expect(shootingRank(board({ metric: "ts_pct" }))!.inputs(row)).toEqual({
    basis: "11 PTS · 6 FGA · 0 FTA",
    volume: "6 FGA · 0 FTA",
  });
  expect(shootingRank(board({ metric: "ts_pct" }))!.inputs(shots).basis).toBe(
    "5 PTS · Attempts unavailable · 6 weighted denominator",
  );
  expect(shootingRank(board({ metric: "efg_pct" }))!.inputs(shots).basis).toBe(
    "5 weighted makes · 6 FGA",
  );
  expect(shootingRank(board({ metric: "fta_rate" }))!.inputs(shots).basis).toBe(
    "5 FTA · 6 FGA",
  );
});

it("checks the displayed period's own attempts in a linked study", () => {
  const stage: GameStage = {
    kind: "games",
    name: "final",
    period: "Q4",
    season: "2025-26",
    season_type: "Regular Season",
    measures: ["efg_pct"],
    rank: { column: "efg_pct", order: "desc" },
    minimums: [{ stat: "fga", minimum: 40, by: ["player"] }],
  };
  const data = {
    view: "final",
    request: {
      version: "2",
      stages: [{ ...stage, name: "before", period: "Q3", minimums: [] }, stage],
    },
  } as StudyResult;
  const rank = shootingRank(data)!;
  expect(rank.minimum).toBe("Minimum 40 field goal attempts per player");
  expect(
    rank.inputs({ rate_inputs: { efg_pct: [32, 43] } } as unknown as StudyRow)
      .basis,
  ).toBe("32 weighted makes · 43 FGA");
  expect(shootingRank({ ...data, view: "before" })?.absence).toBe(
    "No minimum attempts for eFG%",
  );
});

it("only drops the attempt warning when every qualifying path requires positive shooting volume", () => {
  const zero = { stat: "fga" as const, min_value: 0 };
  const positive = { ...zero, strict_min: true };
  const cap = { stat: "fga" as const, max_value: 12 };
  const other = { stat: "pts" as const, min_value: 1 };
  const check = (...steps: GameRequest["steps"]) =>
    shootingRank(board({ steps }))?.absence;
  const warning = "No minimum attempts for FG%";
  expect(check(zero)).toBe(warning);
  expect(check(cap)).toBe(warning);
  expect(check({ ...positive, owner: "opponent" })).toBe(warning);
  expect(check({ op: "or", conditions: [positive, other] })).toBe(warning);
  expect(check({ op: "not", conditions: [positive] })).toBe(warning);
  expect(check(positive)).toBe("");
  expect(
    check({ op: "or", conditions: [positive, { ...zero, min_value: 3 }] }),
  ).toBe("");
  expect(check({ op: "and", conditions: [positive, other] })).toBe("");
  expect(check({ op: "not", conditions: [cap] })).toBe("");
});
it("tells a ceiling on average attempts from a cumulative or average floor", () => {
  const analysis: NonNullable<GameRequest["analysis"]> = {
    version: "1",
    measures: ["fg_pct", "avg_fga"],
    rank_by: "fg_pct",
    minimums: [],
    having: [],
    within: [],
  };
  for (const column of ["avg_fga", "total_fga"] as const) {
    for (const op of ["le", "lt", "ge", "gt", "eq", "ne"] as const) {
      for (const value of [0, 5]) {
        analysis.having = [{ column, op, value }];
        const positive =
          op === "gt" ||
          (["ge", "eq"].includes(op) && value > 0) ||
          (op === "ne" && value === 0);
        expect(shootingRank(board({ analysis }))?.absence).toBe(
          positive ? "" : "No minimum attempts for FG%",
        );
      }
    }
  }
});
