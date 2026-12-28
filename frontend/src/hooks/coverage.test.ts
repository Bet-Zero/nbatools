import { expect, it } from "vitest";
import type { FreshnessResponse } from "../api/types";
import { newRequest } from "../lib/search";
import { coverageNotice } from "./coverage";
import { answer as single } from "../test/singleFixture";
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
  expect(coverageNotice(answer, status)).toEqual({
    text: "Results pending for 2 NBA games.",
  });
  expect(
    coverageNotice(
      { ...answer, request: { ...request, season_type: "Playoffs" } },
      status,
    ),
  ).toBeUndefined();
  expect(
    coverageNotice(
      { ...answer, request: { ...request, end_date: "2026-12-08" } },
      status,
    ),
  ).toBeUndefined();
  expect(
    coverageNotice(
      { ...answer, request: { ...request, season: "2000-01" } },
      status,
    ),
  ).toBeUndefined();
  expect(
    coverageNotice({ ...answer, generation: "before" }, status)?.text,
  ).toContain("earlier data");
  expect(coverageNotice(answer, null)?.text).toContain(
    "could not be confirmed",
  );
});
it("includes a matching upstream season in a linked study and handles a single missing game", () => {
  const last = sample("recent", { season: request.season });
  expect(
    coverageNotice(
      {
        request: {
          version: "2",
          stages: [last, sample("earlier", { season: "2000-01" })],
        },
        generation: "live",
      },
      { ...status, missing_due_game_ids: ["123"] },
    ),
  ).toEqual({ text: "Result pending for 1 NBA game." });
});

it("keeps an open search's delay with the league cutoff when its games are historical", () => {
  const old = single("average");
  old.generation = "live";
  old.request.season = "2001-02";
  old.request.end_season = request.season;
  old.rows[0].sample.end_date = "2010-03-28";
  expect(coverageNotice(old, status)).toEqual({
    atCutoff: true,
    text: request.season.replace("-", "–") + " update delayed",
  });
  old.rows[0].sample.end_date = request.season.slice(0, 4) + "-05-28";
  expect(coverageNotice(old, status)?.atCutoff).toBe(true);
  expect(
    coverageNotice({ ...old, generation: "stale" }, status)?.text,
  ).toContain("earlier data");
  expect(
    coverageNotice({ ...old, generation: "stale" }, status)?.atCutoff,
  ).toBeFalsy();
  expect(
    coverageNotice(old, {
      ...status,
      seasons: status.seasons.map((s) => ({ ...s, status: "failed" })),
    })?.text,
  ).toContain("failed");
  old.rows[0].sample.end_date = request.season.slice(0, 4) + "-11-06";
  expect(coverageNotice(old, status)).toEqual({
    text: "Results pending for 2 NBA games.",
  });
  old.request.end_season = "2021-22";
  expect(coverageNotice(old, status)).toBeUndefined();
});
