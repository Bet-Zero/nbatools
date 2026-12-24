import { afterEach, expect, it, vi } from "vitest";
import { fetchBox, type GameBox } from "./client";
import type { Game } from "./search";

const game: Game = {
  game_id: "0022500003",
  game_date: "2025-10-23",
  team_id: 1,
  opponent_team_id: 2,
  wl: "W",
  venue: "home",
  team_abbr: "PHI",
  opponent_team_abbr: "CLE",
  pts: 99,
  reb: 50,
  ast: 26,
  stats: { team_pts: 99, opp_pts: 94 },
};
const scope = { season: "2025-26", season_type: "Regular Season" } as const;
const response = (generation: string): GameBox => ({
  generation,
  game_id: game.game_id,
  date: game.game_date,
  teams: [1, 2].map((id) => ({
    id,
    venue: id === 1 ? "home" : "away",
    abbr: id === 1 ? "PHI" : "CLE",
    stats: { pts: id === 1 ? 99 : 94 },
    periods: { Q1: 24, Q2: 21, Q3: 20, Q4: id === 1 ? 34 : 29 },
    players: [
      { id, name: "Player " + id, participation: "played", stats: { pts: 3 } },
    ],
  })),
  nonparticipants: {
    status: "unavailable",
    inactive_available: true,
    inactive_checked: false,
  },
});
const reply = (box: GameBox) => Response.json({ ok: true, box });
afterEach(() => vi.unstubAllGlobals());

it("keeps the original final through a failed supplement and caches the verified listing", async () => {
  const box = response("listed");
  const full = structuredClone(box);
  full.nonparticipants = {
    status: "listed",
    inactive_checked: true,
    inactive_available: false,
  };
  full.teams[0].players.push({
    id: 3,
    name: "Listed",
    participation: "did_not_play",
    listing: "inactive",
    stats: {},
  });
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(reply(box))
    .mockResolvedValueOnce(reply(box))
    .mockResolvedValueOnce(reply(full));
  vi.stubGlobal("fetch", fetch);
  const get = (extra = false) =>
    fetchBox(game, scope, "listed", new AbortController().signal, extra);
  expect(await get()).toEqual(box);
  await expect(get(true)).rejects.toThrow(/inactive report/);
  expect(await get()).toEqual(box);
  expect(await get(true)).toEqual(full);
  expect(await get()).toEqual(full);
  expect(fetch).toHaveBeenCalledTimes(3);
  expect(JSON.parse(fetch.mock.calls[2][1].body).box.include_inactive).toBe(
    true,
  );
});

it("rejects conflicting participant IDs, credits, periods and final scores", async () => {
  const changes: ((box: GameBox) => void)[] = [
    (box) => (box.teams[0].players[0].id = 2),
    (box) => (box.teams[0].players[0].participation = "did_not_play"),
    (box) => (box.teams[0].players[0].side_disputed = true),
    (box) => (box.teams[0].periods!.Q1 = 25),
    (box) => (box.teams[1].periods!.OT = 0),
    (box) => {
      box.teams[0].periods = undefined;
      box.teams[0].stats.pts = 102;
    },
  ];
  for (const change of changes) {
    const box = response("conflict");
    change(box);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(box)));
    await expect(
      fetchBox(game, scope, "conflict", new AbortController().signal),
    ).rejects.toThrow();
  }
});

it("compares a period record with the final and leaves disputed participation unresolved", async () => {
  const box = response("period");
  box.teams[0].players[0] = {
    id: 9,
    name: "Unknown",
    participation: "unknown",
    side_disputed: true,
    stats: {},
  };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(box)));
  const record = {
    ...game,
    stats: {
      period: "Q3",
      team_pts: 20,
      opp_pts: 20,
      final_team_pts: 99,
      final_opp_pts: 94,
    },
  };
  expect(
    await fetchBox(record, scope, "period", new AbortController().signal),
  ).toEqual(box);
});
