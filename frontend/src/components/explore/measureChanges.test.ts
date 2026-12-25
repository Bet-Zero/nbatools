import { expect, it } from "vitest";
import type { ColumnId, GameRequest } from "../../api/search";
import { newRequest, describeRequest } from "../../lib/search";
import { validRequest } from "../../lib/answerLink";
import { follow } from "./split";
import { gameChanges } from "./refine";

const total: GameRequest = {
  ...newRequest(),
  season: "2025-26",
  player_ids: [1],
  steps: [{ player_id: 2, state: "without" }, { wl: "W" }],
  rank: null,
  calculation: "total",
};

it("qualifies before venue splits and keeps the original attempt denominator", () => {
  const shooting: GameRequest = {
    ...total,
    metric: "fg3_pct",
    calculation: "rate",
    minimum: 7,
    min_attempts: 50,
    group_by: "player_venue",
  };
  const mixed = edit(shooting, "Add APG");
  expect(mixed.analysis?.minimums).toEqual([
    { stat: "games", minimum: 7, by: ["player"] },
    { stat: "fg3a", minimum: 50, by: ["player"] },
  ]);
  expect(mixed.analysis?.measures).toEqual(["fg3_pct", "avg_ast"]);
  expect(mixed.group_by).toBe("player_venue");
  const apg = edit(shooting, "APG");
  expect(apg.analysis?.measures).toEqual(["avg_ast"]);
  expect(apg.analysis?.minimums).toEqual(mixed.analysis?.minimums);
  expect(gameChanges(shooting, "FG%")).toEqual([]);
  expect(edit(shooting, "Replace 3P% with FG%").analysis?.minimums).toEqual(
    mixed.analysis?.minimums,
  );
});

function edit(q: GameRequest, words: string) {
  const changes = gameChanges(q, words);
  expect(changes).toHaveLength(1);
  const next = changes[0].request;
  expect(validRequest(next)).toBe(true);
  expect(next.steps).toEqual(q.steps);
  expect(next.player_ids).toEqual(q.player_ids);
  expect(next.season).toBe(q.season);
  return next;
}

it.each([
  ["APG", "ast", "average"],
  ["assists per game", "ast", "average"],
  ["How about AST/G?", "ast", "average"],
  ["average assists", "ast", "average"],
  ["assists on average", "ast", "average"],
  ["give me assists per contest", "ast", "average"],
  ["per game", "pts", "average"],
  ["make that per-game", "pts", "average"],
  ["points per appearance", "pts", "average"],
  ["switch to RPG", "reb", "average"],
  ["show 3PM/G", "fg3m", "average"],
  ["total rebounds", "reb", "total"],
  ["assists", "ast", "total"],
  ["effective field goal percentage", "efg_pct", "rate"],
  ["free throw rate", "fta_rate", "rate"],
  ["3PT%", "fg3_pct", "rate"],
  ["average FG%", "fg_pct", "rate"],
  ["three-point field goal percentage", "fg3_pct", "rate"],
  ["3pt FG%", "fg3_pct", "rate"],
  ["three-point field goals made per game", "fg3m", "average"],
  ["total three-point field goal attempts", "fg3a", "total"],
  ["game score per game", "game_score", "average"],
  ["AST%", "ast_pct", "rate"],
])("resolves %s after total points", (words, metric, calculation) => {
  const next = edit(total, words);
  expect(next).toEqual({ ...total, metric, calculation });
  expect(follow(total, words)).toEqual(next);
});

it("can request a measured value over a record or a game count without guessing an additional column", () => {
  const record: GameRequest = {
    ...total,
    subject: "team",
    team_ids: [6],
    player_ids: null,
    group_by: "team",
    calculation: "record",
  };
  expect(edit(record, "APG")).toEqual({
    ...record,
    metric: "ast",
    calculation: "average",
  });
  expect(edit(record, "win percentage")).toEqual({
    ...record,
    metric: "win_pct",
    calculation: "rate",
  });
  const count = { ...total, calculation: "count" as const };
  expect(edit(count, "total assists")).toEqual({ ...total, metric: "ast" });
  expect(gameChanges(count, "Add APG")).toEqual([]);
  expect(gameChanges(record, "total")).toEqual([]);
});

it("distinguishes adding, replacing and changing the unit of one field", () => {
  const mixed = edit(total, "Add APG");
  expect(mixed.analysis?.measures).toEqual(["total_pts", "avg_ast"]);
  expect(mixed.calculation).toBe("total");
  expect(describeRequest(mixed)).toContain("Total points, Assists per game");
  const swap = edit(total, "Replace points with APG");
  expect(swap).toMatchObject({ metric: "ast", calculation: "average" });
  expect(swap.analysis?.measures).toEqual(["avg_ast"]);
  expect(edit(swap, "totals instead").analysis?.measures).toEqual([
    "total_ast",
  ]);
  expect(edit(mixed, "Change assists to totals").analysis?.measures).toEqual([
    "total_pts",
    "total_ast",
  ]);
  expect(edit(mixed, "PPG").analysis?.measures).toEqual(["avg_pts", "avg_ast"]);
  expect(edit(mixed, "Add FG% and total rebounds").analysis?.measures).toEqual([
    "total_pts",
    "avg_ast",
    "fg_pct",
    "total_reb",
  ]);
  expect(
    edit(total, "PPG, total assists and FTA/FGA").analysis?.measures,
  ).toEqual(["avg_pts", "total_ast", "fta_rate"]);
  expect(edit(edit(total, "TS%"), "total assists")).toEqual({
    ...total,
    metric: "ast",
  });
});

it("keeps separate units for the same box field and asks which to replace", () => {
  const two = edit(total, "also show points per game");
  expect(two.analysis?.measures).toEqual(["total_pts", "avg_pts"]);
  expect(
    gameChanges(two, "replace points with APG").map(
      (c) => c.request.analysis?.measures,
    ),
  ).toEqual([
    ["avg_ast", "avg_pts"],
    ["total_pts", "avg_ast"],
  ]);
  expect(edit(two, "replace PPG with RPG").analysis?.measures).toEqual([
    "total_pts",
    "avg_reb",
  ]);
  expect(
    edit(two, "replace total points with assists").analysis?.measures,
  ).toEqual(["total_ast", "avg_pts"]);
  expect(follow(two, "replace points with APG")).toBeNull();
});

it("retains rank, grouping, tie policy, qualifiers and unrelated cutoffs", () => {
  const board: GameRequest = {
    ...total,
    player_ids: null,
    steps: [{ wl: "W" }],
    minimum: 10,
    group_by: ["player", "season", "venue"],
    rank: "desc",
    limit: 5,
    include_ties: true,
  };
  const mixed = edit(board, "add APG");
  expect(mixed.analysis).toMatchObject({
    measures: ["total_pts", "avg_ast"],
    rank_by: "total_pts",
    top: 5,
    minimums: [{ stat: "games", minimum: 10, by: ["player", "season"] }],
  });
  const having = [
    { column: "total_pts" as ColumnId, op: "ge" as const, value: 200 },
  ];
  const qualified = { ...mixed, analysis: { ...mixed.analysis!, having } };
  const ranked = edit(qualified, "Rank by APG");
  expect(ranked.analysis?.rank_by).toBe("avg_ast");
  expect(edit(ranked, "replace APG with total assists").analysis).toEqual({
    ...ranked.analysis,
    measures: ["total_pts", "total_ast"],
    rank_by: "total_ast",
    having,
  });
  expect(gameChanges(qualified, "replace points with rebounds")).toEqual([]);
  const other = edit(edit(board, "add assists"), "Rank by APG");
  expect(other.analysis?.rank_by).toBe("avg_ast");
  expect(other.analysis?.measures).toContain("total_ast");
});

it.each([
  "Total APG",
  "add total FG%",
  "assists per game except home",
  "replace PPG with APG",
  "add total points",
  "avg total points",
  "PPG and unknown",
  "per 48",
  "total FTA/FGA",
  "total points per game",
])("rejects contradictory or unmatched units in %s", (words) => {
  expect(gameChanges(total, words)).toEqual([]);
});
