import { expect, it } from "vitest";
import type { Game } from "../api/search";
import type { Support, StudyResult } from "../api/study";
import { groupNames, groupPage } from "./groupDisplay";
import { evidenceGames } from "./studyGames";

const game = (game_id: string, player_name: string): Game => ({
  game_id,
  player_name,
  game_date: "2025-10-21",
  team_id: 1,
  opponent_team_id: 2,
  team_abbr: "AAA",
  opponent_team_abbr: "BBB",
  venue: "home",
  wl: "W",
  pts: 10,
  reb: 6,
  ast: 5,
});

const records: Support[] = [
  { stage: "shots", game: game("0022500001", "Blue") },
  { stage: "away", game: game("0022500001", "Green") },
  { stage: "shots", game: game("0022500001", "Red") },
  { stage: "ratings" },
  { stage: "shots", game: game("0022500002", "Brown") },
];

it("keeps the clicked participant but steps through distinct games from that source", () => {
  const navigate = evidenceGames(records);
  expect(navigate(records[2])).toEqual({
    games: [records[2].game, records[4].game],
    positions: [0, 4],
  });
  expect(navigate(records[0])?.games[0]).toBe(records[0].game);
  expect(navigate(records[1])?.positions).toEqual([1]);
  expect(navigate(records[3])).toBeUndefined();
  expect(
    navigate({ stage: "shots", game: game("unknown", "Blue") }),
  ).toBeUndefined();
});

it("paginates evidence separately from the calculated group and retains duplicate events", () => {
  const result = {
    view: "comparison",
    offset: 0,
    page_size: 2,
    has_more: false,
    drill: 3,
    rows: [{ labels: { player: "Blue" } }],
    support: { records, count: records.length },
  } as unknown as StudyResult;
  const page = groupPage(result, 2, 2) as StudyResult;
  expect(page.rows).toBe(result.rows);
  expect(page.support?.records).toEqual(records.slice(2, 4));
  expect(page.has_more).toBe(true);
  expect(page.drill).toBe(3);
  expect(groupNames(page)[0]).toContain("Red");
  expect(
    groupNames(result).filter((n) => n.includes("0022500001")),
  ).toHaveLength(3);
});
