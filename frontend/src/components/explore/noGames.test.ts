import { expect, it } from "vitest";
import { newRequest } from "../../lib/search";
import type { GameResult } from "../../api/search";
import { noGames } from "./noGames";

const result = {
  request: {
    ...newRequest(),
    rank: null,
    season: "2025-26",
    player_ids: [1],
    steps: [
      { wl: "W" },
      { stat: "ast", min_value: 28 },
      { player_id: 2, state: "without" },
    ],
  },
  complete: true,
  rows: [],
  group_count: 0,
  matched: { performances: 0 },
  identities: {
    teams: [{ id: 4, name: "Denver Nuggets" }],
    players: [
      { id: 1, name: "Tyrese Maxey" },
      { id: 2, name: "Joel Embiid" },
    ],
  },
} as unknown as GameResult;
it("distinguishes a confirmed zero from an average and keeps the rest of the question", () => {
  const reply = noGames(result);
  expect(reply?.title).toBe("0 wins with 28+ assists");
  expect(reply?.context).toBe("Tyrese Maxey · without Joel Embiid");
  expect(reply?.next).toEqual({
    ...result.request,
    steps: [{ wl: "W" }, { player_id: 2, state: "without" }],
  });
});
it("can drop a named opponent without claiming the player's affiliation", () => {
  const request = { ...result.request, steps: [], opponent_ids: [4] };
  const reply = noGames({ ...result, request });
  expect(reply?.context).toBe("Tyrese Maxey · vs Denver Nuggets");
  expect(reply?.next.opponent_ids).toBeUndefined();
});
it("does not turn an unresolved sample or a more complex filter into zero games", () => {
  for (const mixed of [
    { complete: false },
    { excluded: 1 },
    { display_complete: false },
    { matched: { performances: 1 } },
    {
      request: {
        ...result.request,
        steps: [{ last: 2 }, ...result.request.steps],
      },
    },
    { request: { ...result.request, period: "Q1" } },
    {
      request: {
        ...result.request,
        steps: [{ stat: "pts", min_value: 40, strict_min: true }],
      },
    },
  ]) {
    expect(noGames({ ...result, ...mixed } as GameResult)).toBeUndefined();
  }
});
