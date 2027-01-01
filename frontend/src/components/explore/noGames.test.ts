import { answerFor } from "./answer";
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

it("answers a confirmed zero after a lookback and removes only the trailing condition", () => {
  const request: GameResult["request"] = {
    ...result.request,
    steps: [{ last: 10 }, { stat: "reb", min_value: 13 }],
  };
  const reply = noGames({ ...result, unit: "PPG", request });
  expect(reply?.who).toBe("Tyrese Maxey");
  expect(reply?.unit).toBe("games");
  expect(reply?.tag).toContain("PPG");
  expect(reply?.sentence).toMatch(
    /looking back up to 10 games, Tyrese Maxey had no games.*at least 13 rebounds.*2025–26/i,
  );
  expect(reply?.next).toEqual({ ...request, steps: [{ last: 10 }] });
  expect(reply?.action).toContain("13+ REB");
  expect(reply?.context).toMatch(
    /no 13\+ REB games among .*recent appearances.*up to 10/i,
  );
  for (const bad of [
    { complete: false },
    { membership_complete: false },
    { additional_possible_groups: 1 },
    { excluded: 1 },
    { rank_complete: false },
  ])
    expect(
      noGames({ ...result, request, ...bad } as GameResult),
    ).toBeUndefined();
});

it("keeps each opponent on the requested side of the cutoff in a zero answer", () => {
  const q: GameResult["request"] = {
    ...result.request,
    steps: [{ side: "opponent", ids: [4] }, { last: 5 }, { wl: "L" }],
  };
  const before = noGames({ ...result, request: q });
  expect(before?.sentence).toMatch(
    /up to 5 games against the Denver Nuggets, Tyrese Maxey had no losses/,
  );
  expect(before?.unit).toBe("losses");
  expect(before?.next.steps).toEqual(q.steps.slice(0, 2));
  const after = noGames({
    ...result,
    request: { ...q, steps: [q.steps[1], q.steps[0]] },
  });
  expect(after?.sentence).toMatch(
    /up to 5 games, Tyrese Maxey did not face the Denver Nuggets/,
  );
  expect(after?.context).toMatch(
    /no meetings with the Denver Nuggets among .*recent appearances.*up to 5/i,
  );
  expect(after?.next.steps).toEqual([{ last: 5 }]);
  expect(
    noGames({ ...result, identities: undefined, request: q }),
  ).toBeUndefined();
});

it("keeps overtime and the requested average intact when no qualifying outcome was recorded", () => {
  const request: GameResult["request"] = {
    ...result.request,
    period: "OT",
    steps: [{ last: 2 }, { wl: "W" }],
  };
  const reply = noGames({ ...result, request, unit: "PTS / overtime game" });
  expect(reply?.sentence).toMatch(/up to 2 OT games, Tyrese Maxey had no wins/);
  expect(reply?.next).toEqual({ ...request, steps: [{ last: 2 }] });
  expect(reply?.action).toMatch(/wins/i);
  expect(reply?.unit).toBe("wins");
});

it("does not turn a season without any OT wins into a last-four total or zero PPG", () => {
  const request: GameResult["request"] = {
    ...result.request,
    period: "OT",
    steps: [{ wl: "W" }, { last: 4 }],
  };
  const reply = noGames({ ...result, request, unit: "PTS / overtime game" });
  expect(reply?.sentence).toMatch(
    /Tyrese Maxey had no wins with an overtime appearance.*2025–26/,
  );
  expect(reply?.tag).toContain("PTS / OT game");
  expect(reply?.tag).toMatch(/up to 4 OT wins/i);
  expect(reply?.context).toMatch(/no wins with an overtime appearance/i);
  expect(reply?.unit).toBe("wins");
  expect(reply?.next).toEqual({ ...request, steps: [{ last: 4 }] });
  expect(reply?.action).toMatch(/wins/i);
});

it("does not label a threshold followed by a cap as a test of the latest games overall", () => {
  const request: GameResult["request"] = {
    ...result.request,
    steps: [{ stat: "ast", min_value: 25 }, { last: 10 }],
  };
  const reply = noGames({ ...result, request, unit: "PPG" });
  expect(reply?.sentence).toMatch(
    /Tyrese Maxey had no games.*at least 25 assists.*2025–26/,
  );
  expect(reply?.tag).toMatch(/up to 10 qualifying games/i);
  expect(reply?.next).toEqual({ ...request, steps: [{ last: 10 }] });
  expect(reply?.action).toMatch(/25\+ AST/);
});

it("keeps a verified date, opposite games and empty outcome together without treating a filtered result as a zero rate", () => {
  const r: GameResult = {
    ...result,
    generation: "now",
    unit: "PPG",
    cutoff: "2026-04-12",
    request: {
      ...result.request,
      steps: [{ player_id: 2 }],
      start_date: "2026-04-12",
      end_date: "2026-04-12",
    },
  };
  r.counterpart = {
    ...r,
    request: { ...r.request, steps: [{ player_id: 2, state: "without" }] },
    group_count: 1,
    rows: [
      {
        player_id: 1,
        player_name: "Tyrese Maxey",
        value: 21,
        sample: { performances: 1, games: 1 },
      },
    ] as GameResult["rows"],
  };
  r.notes = ["Separate material warning."];
  const a = answerFor(r);
  expect(a.layout).toBe("empty");
  expect(a.zero?.compact).toBe("2025–26 regular season · Apr 12, 2026");
  expect(a.zero?.notices).toEqual(["Separate material warning."]);
  expect(a.empty?.title).toMatch(/No matching games/);
  expect(a.zero?.sentence).toMatch(
    /no.*games with Joel Embiid on Apr 12, 2026/i,
  );
  expect(a.zero?.contextLog?.label).toBe("Without Joel Embiid");
  expect(a.zero?.next).toEqual({ ...r.request, steps: [] });
  for (const diff of [
    { membership_complete: false },
    { generation: "was" },
    { has_more: true },
    { cutoff: "2026-04-11" },
  ]) {
    expect(answerFor({ ...r, ...diff }).zero?.contextLog).toBeUndefined();
  }
  for (const diff of [
    { cutoff: "2026-04-09" },
    { matched: { performances: 1 } },
    { excluded: 1 },
    { additional_possible_groups: 1 },
  ]) {
    expect(answerFor({ ...r, ...diff } as GameResult).zero).toBeUndefined();
  }
  r.request = { ...r.request, start_date: "2026-03-12" };
  const range = answerFor(r);
  expect(range.zero?.sentence).toContain("from Mar 12 through Apr 12, 2026");
  expect(range.zero?.contextLog).toBeUndefined();
});
