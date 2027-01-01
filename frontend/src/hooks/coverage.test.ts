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
it("keeps a delayed season on the comparison, not a standalone earlier season drill", () => {
  const before = {
    kind: "games" as const,
    season: "2014-15",
    season_type: "Regular Season" as const,
    name: "then",
    measures: ["avg_pts"],
  };
  const now = { ...before, name: "now", season: request.season };
  const match = {
    kind: "match" as const,
    name: "pair",
    left: "then",
    right: "now",
    on: ["player"],
  };
  const r = {
    generation: "live",
    request: { version: "2" as const, stages: [before, now, match] },
    view: "then",
  };
  expect(coverageNotice(r, status)).toBeUndefined();
  expect(coverageNotice({ ...r, view: "now" }, status)?.text).toContain(
    "2 NBA games",
  );
  expect(coverageNotice({ ...r, view: "pair" }, status)?.text).toContain(
    "2 NBA games",
  );
});

const answer = { request, generation: "live" };
it("makes the league-wide count clear without attributing overdue games to a player or older results", () => {
  expect(coverageNotice(answer, status)).toEqual({
    text:
      request.season.replace("-", "–") +
      " update delayed · 2 NBA games pending league-wide.",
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
  ).toEqual({
    text:
      request.season.replace("-", "–") +
      " update delayed · 1 NBA game pending league-wide.",
  });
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
    text:
      request.season.replace("-", "–") +
      " update delayed · 2 NBA games pending league-wide. The number missing from this sample is unknown.",
  });
  old.request.end_season = "2021-22";
  expect(coverageNotice(old, status)).toBeUndefined();
});

it("keeps the NBA backlog distinct from the unknown number of missed games for a named player or club", () => {
  const now = sample("now", {
    season: request.season,
    team_ids: [5],
    subject: "team",
  });
  for (const q of [
    { ...request, player_ids: [1, 2] },
    { version: "2" as const, stages: [now] },
  ]) {
    const info = coverageNotice({ request: q, generation: "live" }, status);
    expect(info?.text).toContain("2 NBA games pending league-wide.");
    expect(info?.text).toContain(
      "The number missing from this sample is unknown.",
    );
    expect(
      coverageNotice({ request: q, generation: "old" }, status)?.text,
    ).not.toMatch(/2 NBA|number missing/);
  }
});
