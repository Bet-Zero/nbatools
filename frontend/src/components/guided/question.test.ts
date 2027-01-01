import { it, expect } from "vitest";
import {
  requestFor,
  restore,
  resolvedCaption,
  start,
  describe,
  type Choices,
} from "./question";
import { validRequest } from "../../lib/answerLink";

const draft: Choices = {
  ...start("player"),
  season: "2025-26",
  selected: 5,
  measures: ["avg_pts"],
  state: "without",
  partner: 8,
  result: "W",
  last: 5,
};
const roster = [
  { id: 5, name: "Avery One" },
  { id: 8, name: "Bailey Two" },
];
it("distinguishes a player's last five wins from wins in the last five eligible appearances", () => {
  const wins = requestFor(draft)!;
  const within = { ...draft, within: true };
  const games = requestFor(within)!;
  const without = { player_id: 8, state: "without" };
  expect(wins).toEqual({
    subject: "player",
    group_by: "player",
    minimum: 1,
    rank: null,
    season: "2025-26",
    season_type: "Regular Season",
    player_ids: [5],
    steps: [without, { wl: "W" }, { last: 5 }],
    metric: "pts",
    calculation: "average",
  });
  expect(games.steps).toEqual([without, { last: 5 }, { wl: "W" }]);
  expect(describe(draft, null, roster).sentence).toBe(
    "Avery One’s points per game in the last 5 wins without Bailey Two in 2025–26",
  );
  expect(describe(within, null, roster).sentence).toContain(
    "wins from the last 5 games",
  );
  expect(validRequest(wins) && validRequest(games)).toBe(true);
  expect(requestFor(restore(games)!)).toEqual(games);
});
it("carries mixed units, opponent scopes and minimums through to a ranked request", () => {
  const q = requestFor({
    ...start("leaders"),
    measures: ["avg_ast", "total_pts", "fg_pct"],
    minimum: 12,
    against: 17,
    venue: "home",
  })!;
  expect(q).toMatchObject({
    subject: "player",
    metric: "ast",
    calculation: "average",
    rank: "desc",
    minimum: 1,
    steps: [{ venue: "home" }],
    opponent_ids: [17],
    analysis: {
      rank_by: "avg_ast",
      measures: ["avg_ast", "total_pts", "fg_pct"],
      minimums: [{ stat: "games", by: ["player"], minimum: 12 }],
    },
  });
  expect(validRequest(q)).toBe(true);
  expect(requestFor(restore(q)!)).toEqual(q);
});
it("uses the team record and division of the opponent", () => {
  const q = requestFor({ ...start("team"), selected: 7, division: "Pacific" })!;
  expect(validRequest(q)).toBe(true);
  expect(q).toMatchObject({
    group_by: "team",
    team_ids: [7],
    subject: "team",
    calculation: "record",
    steps: [{ field: "division", value: "Pacific", side: "opponent" }],
  });
});
it("keeps the full editor for every unsupported or differently ordered condition", () => {
  const q = requestFor(draft)!;
  expect(
    restore({
      ...q,
      steps: [{ last: 5 }, { player_id: 8, state: "without" }, { wl: "W" }],
    }),
  ).toBeUndefined();
  expect(restore({ ...q, player_ids: [5, 9] })).toBeUndefined();
  expect(restore({ ...q, start_date: "2025-10-18" })).toBeUndefined();
  expect(requestFor({ ...draft, partner: 5 })).toBeUndefined();
});

it("describes a resolved question only with all identities, filters, units and season intact", () => {
  const names = { players: roster, teams: [{ id: 7, name: "Boston Celtics" }] };
  const team = requestFor({
    ...start("team"),
    season: "2025-26",
    selected: 7,
    division: "Atlantic",
  })!;
  expect(resolvedCaption(team, names)).toEqual(
    "Boston Celtics’ record against the Atlantic Division in 2025–26",
  );
  expect(resolvedCaption(team)).toBeUndefined();
  const q = requestFor({
    ...draft,
    measures: ["avg_ast", "total_pts", "fg_pct"],
    season_type: "Playoffs",
  })!;
  expect(resolvedCaption(q, names)).toBe(
    "Avery One’s APG, Total PTS, and FG% in the last 5 wins without Bailey Two in 2025–26 · Playoffs",
  );
  expect(
    resolvedCaption(q, { ...names, players: roster.slice(0, 1) }),
  ).toBeUndefined();
  expect(
    resolvedCaption({ ...q, start_date: "2026-05-01" }, names),
  ).toBeUndefined();
  expect(
    resolvedCaption({ ...q, steps: [...q.steps].reverse() }, names),
  ).toBeUndefined();
});

it("names one game or win in the same order as the resolved steps", () => {
  expect(describe({ ...draft, last: 1 }, null, roster).sentence).toContain(
    "the last win without",
  );
  expect(
    describe({ ...draft, last: 1, within: true }, null, roster).sentence,
  ).toContain("wins from the last game");
  expect(
    describe({ ...draft, last: 1, result: "L" }, null, roster).sentence,
  ).toContain("the last loss without");
});
