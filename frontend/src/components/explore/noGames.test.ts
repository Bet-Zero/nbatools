import { expect, it } from "vitest";
import { newRequest } from "../../lib/search";
import type { GameResult } from "../../api/search";
import { emptyContext, noGames } from "./noGames";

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

it("names a confirmed empty player count without suggesting a made-up maximum or changing the calculation", () => {
  const request = {
    ...result.request,
    calculation: "distinct_players" as const,
    group_by: "all" as const,
    player_ids: undefined,
    steps: [{ stat: "stl" as const, min_value: 50 }],
  };
  const r = { ...result, request };
  const empty = noGames(r);
  expect(empty?.title).toBe("0 players");
  expect(empty?.sentence).toMatch(
    /No player had at least 50 steals in a game during the 2025–26 regular season/,
  );
  expect(noGames({ ...r, membership_complete: false })).toBeUndefined();
  expect(noGames({ ...r, possible_entrants: ["Teammate"] })).toBeUndefined();
  expect(noGames({ ...r, excluded: 1 })).toBeUndefined();
});

it("retains the requested record and team on a confirmed empty participation sample", () => {
  const r: GameResult = {
    ...result,
    unit: "W–L",
    request: {
      ...result.request,
      subject: "team",
      team_ids: [4],
      player_ids: undefined,
      group_by: "team",
      calculation: "record",
      steps: [{ player_id: 2, state: "without" }],
    },
  };
  const reply = noGames(r);
  expect(reply?.tag).toMatch(/Win–loss record.*without Joel Embiid/);
  expect(reply?.sentence).toMatch(
    /Denver Nuggets had no games on record without Joel Embiid.*2025–26.*no win–loss record/,
  );
  expect(reply?.art?.teamId).toBe(4);
  const withTeam = {
    ...r,
    generation: "a",
    request: { ...r.request, steps: [{ player_id: 2 }] },
    group_count: 1,
    rows: [
      {
        team_id: 4,
        team_name: "Denver Nuggets",
        value: 0.5,
        sample: { performances: 4, games: 4, wins: 2, losses: 2 },
      },
    ],
  } as GameResult;
  expect(
    emptyContext({ ...r, generation: "a", counterpart: withTeam })?.sentence,
  ).toMatch(/played in all 4 games on record for the Denver Nuggets/);
  expect(reply?.next.steps).toEqual([]);
  expect(noGames({ ...r, complete: false })).toBeUndefined();
});

it("allows only the complementary verified teammates' games beside an empty answer", () => {
  const q = {
    ...result.request,
    steps: [{ player_id: 2, state: "without" as const }],
  };
  const peer = {
    ...result,
    generation: "a",
    cutoff: "2025-12-22",
    request: { ...q, steps: [{ player_id: 2 }] },
    group_count: 1,
    rows: [
      {
        value: 17,
        player_id: 1,
        player_name: "Tyrese Maxey",
        sample: { performances: 1, games: 1 },
      },
    ],
  } as GameResult;
  const r = {
    ...result,
    request: q,
    generation: peer.generation,
    cutoff: peer.cutoff,
    counterpart: peer,
  };
  expect(emptyContext(r)?.label).toBe("With Joel Embiid");
  for (const bad of [
    { generation: "b" },
    { cutoff: "2025-12-23" },
    { complete: false },
    { excluded: 1 },
    { request: q },
    { rows: [{ ...peer.rows[0], player_name: "Another name" }] },
    { request: { ...peer.request, metric: "ast" as const } },
    { request: { ...peer.request, steps: [{ player_id: 7 }] } },
  ]) {
    expect(
      emptyContext({ ...r, counterpart: { ...peer, ...bad } }),
    ).toBeUndefined();
  }
});
