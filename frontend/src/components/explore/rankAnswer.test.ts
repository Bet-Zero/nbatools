import { expect, it } from "vitest";
import { newRequest } from "../../lib/search";
import { cutoffNote, rankAnswer } from "./rankAnswer";
import type { GameResult } from "../../api/search";

const result = {
  request: {
    ...newRequest(),
    rank: "desc",
    season: "2024-25",
    group_by: "player",
    metric: "pts",
    calculation: "average",
    minimum: 10,
    steps: [{ wl: "W" }, { stat: "ast", min_value: 5 }],
  },
  complete: true,
  rows: [{ rank: 1, tied: 1, player_name: "Jordan Mills", value: 28 }],
} as unknown as GameResult;

it("names the player whose place is in doubt without assuming a particular replacement", () => {
  const uncertain = {
    ...result,
    complete: false,
    membership_complete: false,
    group_count: 2,
    request: { ...result.request, analysis: { top: 2, within: [] } },
    rows: [
      {
        player_name: "Verified Leader",
        evidence: { membership_complete: true },
      },
      {
        player_name: "Open Question",
        evidence: { membership_complete: false, rank_range: [2, 3] },
      },
    ],
  } as unknown as GameResult;
  expect(cutoffNote(uncertain)).toContain(
    "Open Question could finish 2nd or 3rd.",
  );
  expect(cutoffNote({ ...uncertain, has_more: true })).toBeUndefined();
  expect(
    cutoffNote({ ...uncertain, membership_complete: true }),
  ).toBeUndefined();
  expect(
    cutoffNote({ ...uncertain, rows: uncertain.rows.slice(1) }),
  ).toBeUndefined();
  uncertain.rows[1].evidence!.rank_range = [1, 2];
  expect(cutoffNote(uncertain)).toBeUndefined();
});
it("keeps the sample floor separate from each appearance test", () => {
  expect(rankAnswer(result, "PPG")).toEqual({
    summary:
      "Mills averaged the most points per game in wins with at least 5 assists.",
    scope: "2024-25 regular season · Minimum 10 such games per player",
  });
  const exact = structuredClone(result);
  exact.request.steps = [
    { wl: "L" },
    { venue: "away" },
    { stat: "ast", min_value: 6, max_value: 6 },
  ];
  exact.request.rank = "asc";
  expect(rankAnswer(exact, "PPG")?.summary).toBe(
    "Mills averaged the fewest points per game in road losses with exactly 6 assists.",
  );
});
it("leaves detailed results in charge for ties, uncertain leaders and ordered or unrecognized filters", () => {
  const tied = structuredClone(result);
  tied.rows[0].tied = 2;
  expect(rankAnswer(tied, "PPG")).toBeUndefined();
  expect(rankAnswer({ ...result, complete: false }, "PPG")).toBeUndefined();
  for (const steps of [
    [{ last: 6 }],
    [{ stat: "ast" as const, owner: "opponent" as const, min_value: 9 }],
  ]) {
    const ordered = structuredClone(result);
    ordered.request.steps.push(...steps);
    expect(rankAnswer(ordered, "PPG")).toBeUndefined();
  }
});
