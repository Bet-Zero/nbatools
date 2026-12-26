import { expect, it } from "vitest";
import type { Game } from "../../api/search";
import { orderedGames, defaultLog } from "./logs";

it("uses supported sub-minute times in the same units as the rest of a log", () => {
  const games = [
    { stats: { minutes: 0, appearance_seconds: 30 } },
    { stats: { minutes: 0.3, appearance_seconds: null } },
  ].map(
    ({ stats }, i): Game => ({
      team_id: 1,
      opponent_team_id: 2,
      team_abbr: "AAA",
      opponent_team_abbr: "BBB",
      wl: "W",
      venue: "home",
      game_id: String(i),
      game_date: "2025-11-0" + (i + 1),
      pts: 0,
      ast: 0,
      reb: 0,
      stats,
    }),
  );
  expect(orderedGames(games, { ...defaultLog, sort: "minutes" })[0]).toBe(
    games[0],
  );
});

it("orders all games by a signed result, keeps unknowns last and leaves chronology alone", () => {
  const games = [-7, 5, null, 9, 5].map((margin, i) => ({
    team_id: 1,
    opponent_team_id: 2,
    team_abbr: "AAA",
    opponent_team_abbr: "BBB",
    wl: "W",
    pts: 20,
    reb: 2,
    ast: 3,
    game_date: "2026-01-0" + (i + 1),
    game_id: String(i),
    stats: { margin },
    venue: i % 2 ? "home" : "away",
  })) as Game[];
  const sorted = { ...defaultLog, sort: "Result" };
  expect(orderedGames(games, sorted).map((g) => g.game_id)).toEqual([
    "3",
    "4",
    "1",
    "0",
    "2",
  ]);
  expect(
    orderedGames(games, { ...sorted, asc: true }).map((g) => g.game_id),
  ).toEqual(["0", "4", "1", "3", "2"]);
  expect(
    orderedGames(games, { ...sorted, venue: "away" }).map((g) => g.game_id),
  ).toEqual(["4", "0", "2"]);
  expect(games.map((g) => g.game_id)).toEqual(["0", "1", "2", "3", "4"]);
});
