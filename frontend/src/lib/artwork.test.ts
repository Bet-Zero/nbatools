import { it, expect } from "vitest";
import { parseIndex, resolveArt, artSeason } from "./artwork";

const base = "https://" + "a".repeat(32) + ".r2.cloudflarestorage.com";
const url = base + "/nbatools-artwork/v1/images/" + "0".repeat(64) + ".webp";
const jersey = {
  player: 1,
  team: 2,
  club: "BOS",
  season: "2026-27",
  export: false,
  thumb: url,
  card: url,
};
const neutral = { ...jersey, team: 0, club: "", season: "*", export: true };
const logo = { ...jersey, player: 0 };
const index = parseIndex({ version: 1, assets: [jersey, neutral, logo] });

it("maps exact NBA IDs and sample aliases to the right variants", () => {
  const subject = { person: 1, team: "bos", season: "2026-27" };
  const keys = resolveArt(index, "thumbnail", subject);
  expect(keys).toEqual([
    "1/BOS/2026-27/thumb",
    "1//*/thumb",
    "0/BOS/2026-27/thumb",
  ]);
  expect(index.get(keys[0])?.share).toBe(false);
  expect(resolveArt(index, "portrait", { ...subject, teamId: 2 })).toEqual([
    "1/2/2026-27/card",
    "1//*/card",
  ]);
  expect(resolveArt(index, "watermark", subject)).toEqual([
    "0/BOS/2026-27/card",
  ]);
  expect(resolveArt(index, "mark", { teamId: 2, season: "2026-27" })).toEqual([
    "0/2/2026-27/thumb",
  ]);
});
it("cannot reuse a current uniform for a different or ambiguous sample", () => {
  const season = artSeason({ season: "2026-27", end_season: "2027-28" });
  expect(season).toBeUndefined();
  const range = { season: "2026-27", end_season: "2027-28" };
  expect(artSeason(range, "2027-28")).toBe("2027-28");
  expect(artSeason(range, 2027)).toBeUndefined();
  for (const s of [
    { team: "BOS", season },
    { team: "BOS", season: "2019-20" },
    { team: "BOS / NYK", season: "2026-27" },
    { team: "SEA", teamId: 2, season: "2026-27" },
  ]) {
    expect(resolveArt(index, "portrait", { person: 1, ...s })).toEqual([
      "1//*/card",
    ]);
    expect(resolveArt(index, "watermark", s)).toEqual([]);
  }
  expect(resolveArt(index, "portrait", { person: -1 })).toEqual([]);
  expect(resolveArt(index, "mark", { team: "../BOS" })).toEqual([]);
});
it("rejects injected URLs, ambiguous clubs and non-boolean permissions", () => {
  for (const row of [
    { ...jersey, export: "yes" },
    { ...jersey, club: "../BOS" },
    ...[
      "data:image/png;base64,abc",
      "https://cdn.nba.com/unapproved.webp",
      url.replace(base, "https://example.org"),
      url.replace("artwork", "data"),
      url.replace("https", "http"),
      url.replace(".webp", ".svg"),
    ].map((card) => ({ ...jersey, card })),
  ]) {
    expect(() => parseIndex({ version: 1, assets: [row] })).toThrow();
  }
  expect(() =>
    parseIndex({ version: 1, assets: [jersey, { ...jersey, team: 4 }] }),
  ).toThrow();
});
