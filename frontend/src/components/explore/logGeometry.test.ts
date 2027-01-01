import { expect, it } from "vitest";
import { logTracks } from "./logGeometry";

const row = [
  { width: 108 },
  { width: 46 },
  { metric: "pts", width: 46 },
  { metric: "reb", width: 46 },
  { metric: "ast", width: 46 },
];

it("shares the requested stat positions and divides the remaining space among game identifiers", () => {
  const tracks = logTracks(row, ["pts", "reb", "ast"], 16)!;
  expect(tracks.slice(0, 3).reduce((sum, width) => sum + width, 0)).toBeCloseTo(
    154,
  );
  expect(tracks.slice(3)).toEqual([46, 46, 46]);
});

it("keeps extra fields separate and avoids aligning unrelated credits or cramped labels", () => {
  expect(logTracks(row, ["pts", "opp_reb"], 16)?.slice(3)).toEqual([46, 72]);
  expect(logTracks(row, ["opp_pts"], 16)).toBeUndefined();
  expect(logTracks(row, ["pts"], 22)).toBeUndefined();
  expect(
    logTracks([{ width: 160 }, { width: 60 }], ["pts"], 16),
  ).toBeUndefined();
});
