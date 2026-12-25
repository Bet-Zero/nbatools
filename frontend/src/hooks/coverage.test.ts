import { expect, it } from "vitest";
import type { FreshnessResponse } from "../api/types";
import { newRequest } from "../lib/search";
import { coverageNote } from "./coverage";
import { sample } from "../components/study/examples";
const request = newRequest();
const status = {
  status: "stale",
  current_through: "2026-12-22",
  active_generation: "live",
  missing_due_game_ids: ["1", "2"],
  seasons: [
    {
      status: "stale",
      season: request.season,
      season_type: "Regular Season",
      current_through: "2026-12-22",
    },
  ],
} as FreshnessResponse;
const answer = { request, generation: "live" };
it("makes the league-wide count clear without attributing overdue games to a player or older results", () => {
  expect(coverageNote(answer, status)).toBe("2 games are overdue league-wide.");
  expect(
    coverageNote(
      { ...answer, request: { ...request, season_type: "Playoffs" } },
      status,
    ),
  ).toBeUndefined();
  expect(
    coverageNote(
      { ...answer, request: { ...request, end_date: "2026-12-08" } },
      status,
    ),
  ).toBeUndefined();
  expect(
    coverageNote(
      { ...answer, request: { ...request, season: "2000-01" } },
      status,
    ),
  ).toBeUndefined();
  expect(coverageNote({ ...answer, generation: "before" }, status)).toContain(
    "earlier data",
  );
  expect(coverageNote(answer, null)).toContain("could not be confirmed");
});
it("includes a matching upstream season in a linked study and handles a single missing game", () => {
  const last = sample("recent", { season: request.season });
  expect(
    coverageNote(
      {
        request: {
          version: "2",
          stages: [last, sample("earlier", { season: "2000-01" })],
        },
        generation: "live",
      },
      { ...status, missing_due_game_ids: ["123"] },
    ),
  ).toBe("1 game is overdue league-wide.");
});
