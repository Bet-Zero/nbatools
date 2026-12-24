import { expect, it } from "vitest";
import type { Game } from "../../api/search";
import { orderedGames, defaultLog } from "./logs";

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
