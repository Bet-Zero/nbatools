import { expect, it } from "vitest";
import { artMatch, artSeason, parseIndex, resolveArt } from "./artwork";
import { rowArt, sampleTeam } from "../components/explore/artwork";
import type { GameRequest, ResultRow } from "../api/search";

const origin = "http://127.0.0.1:5190";
const url = origin + "/nbatools-artwork/v1/images/" + "1".repeat(64) + ".webp";
const photo = {
  player: 12,
  team: 1610612755,
  club: "PHI",
  season: "2026-27",
  card: url,
  thumb: url,
  export: false,
};
const mark = { ...photo, player: 0 };
const subject = { person: 12, season: "2025-26", team: "phi" };
const index = (...assets: (typeof photo)[]) =>
  parseIndex({ version: 1, assets }, origin);

it("orders exact and nearest same-club sources independent of input order, preferring earlier ties", () => {
  const photos = ["2026-27", "2025-26", "2022-23", "2024-25"].map((season) => ({
    ...photo,
    season,
  }));
  for (const list of [photos, photos.toReversed()]) {
    const collection = index(...list, mark);
    const keys = resolveArt(collection, "portrait", subject);
    expect(keys).toEqual([
      "12/PHI/2025-26/card",
      "12/PHI/2024-25/card",
      "12/PHI/2026-27/card",
      "12/PHI/2022-23/card",
    ]);
    expect(
      keys.map((k) => artMatch(collection.get(k)!, subject.season)),
    ).toEqual(["exact", "representative", "representative", "representative"]);
    expect(resolveArt(collection, "thumbnail", subject)).toEqual([
      ...keys.map((k) => k.replace("card", "thumb")),
      "0/PHI/2026-27/thumb",
    ]);
    expect(collection.size).toBe(20);
  }
});

it("keeps exact neutral, team, timeless and missing-image fallbacks distinct", () => {
  const neutral = { ...photo, team: 0, club: "" };
  const collection = index(
    photo,
    mark,
    { ...neutral, season: subject.season },
    { ...neutral, season: "*" },
  );
  expect(resolveArt(collection, "portrait", subject)).toEqual([
    "12//2025-26/card",
    "12/PHI/2026-27/card",
    "12//*/card",
  ]);
  expect(
    resolveArt(collection, "portrait", {
      ...subject,
      team: "MIA",
      season: "2024-25",
    }),
  ).toEqual(["12//*/card"]);
  expect(
    resolveArt(collection, "thumbnail", { ...subject, person: 999 }),
  ).toEqual(["0/PHI/2026-27/thumb"]);
  expect(
    resolveArt(collection, "portrait", { ...subject, person: 999 }),
  ).toEqual([]);
  expect(resolveArt(index(neutral), "portrait", subject)).toEqual([]);
});

it("uses the observed club for each stint and never chooses one for a mixed or unknown sample", () => {
  const collection = index(photo, mark, {
    ...photo,
    team: 1610612747,
    club: "LAL",
    season: "2023-24",
  });
  function row(teams: string[], season: string) {
    return rowArt(
      { player_id: 12, team_abbrs: teams } as ResultRow,
      { season, subject: "player" } as GameRequest,
    );
  }
  expect(resolveArt(collection, "portrait", row(["PHI"], "2022-23"))).toEqual([
    "12/PHI/2026-27/card",
  ]);
  expect(resolveArt(collection, "portrait", row(["LAL"], "2023-24"))).toEqual([
    "12/LAL/2023-24/card",
  ]);
  expect(resolveArt(collection, "portrait", row(["PHI"], "2025-26"))).toEqual([
    "12/PHI/2026-27/card",
  ]);
  for (const s of [
    row(["PHI", "LAL"], "2025-26"),
    row([], "2025-26"),
    row(["NYK"], "2025-26"),
    { ...subject, teamId: 1610612747 },
    { ...subject, teamId: -1 },
    { ...subject, team: "PHI / LAL", teamId: photo.team },
    {
      ...subject,
      season: artSeason({ season: "2024-25", end_season: "2025-26" }),
    },
    { ...subject, season: "2025-27" },
    { ...subject, season: "2027-28" },
  ])
    expect(resolveArt(collection, "portrait", s)).toEqual([]);
});

it("does not cross relocation, name or kit boundaries even for numeric-only franchise lookups", () => {
  for (const [team, club, prior, season] of [
    [1610612760, "OKC", "SEA", "2007-08"],
    [1610612751, "BKN", "NJN", "2011-12"],
    [1610612763, "MEM", "VAN", "2000-01"],
    [1610612740, "NOP", "NOH", "2012-13"],
    [1610612740, "NOP", "NOK", "2006-07"],
    [1610612766, "CHA", "CHH", "2001-02"],
    [1610612766, "CHA", "CHA", "2013-14"],
    [1610612746, "LAC", "LAC", "2023-24"],
    [1610612753, "ORL", "ORL", "2024-25"],
    [1610612762, "UTA", "UTA", "2024-25"],
    [1610612745, "HOU", "HOU", "2025-26"],
  ] as const) {
    const collection = index({ ...photo, team, club }, { ...mark, team, club });
    for (const input of [
      { teamId: team },
      { team: prior },
      { teamId: team, team: prior },
    ]) {
      const s = { person: photo.player, season, ...input };
      expect(resolveArt(collection, "portrait", s)).toEqual([]);
      expect(resolveArt(collection, "watermark", s)).toEqual([]);
    }
  }
});

it("distinguishes a matching jersey from a newer primary logo and supports historical donors", () => {
  const bkn = { ...photo, team: 1610612751, club: "BKN" };
  const njn = { ...bkn, club: "NJN", season: "2010-11" };
  const collection = index(
    bkn,
    njn,
    { ...bkn, player: 0 },
    { ...njn, player: 0 },
  );
  const s = { person: photo.player, teamId: bkn.team, season: "2023-24" };
  expect(resolveArt(collection, "portrait", s)).toEqual([
    "12/1610612751/2026-27/card",
  ]);
  expect(resolveArt(collection, "mark", s)).toEqual([]);
  expect(resolveArt(collection, "mark", { ...s, season: "2024-25" })).toEqual([
    "0/1610612751/2026-27/thumb",
  ]);
  expect(
    resolveArt(collection, "portrait", { ...s, season: "2009-10" }),
  ).toEqual(["12/1610612751/2010-11/card"]);
  expect(
    resolveArt(collection, "portrait", {
      ...s,
      season: "2009-10",
      team: "BKN",
    }),
  ).toEqual([]);
});

it("fails closed on invalid seasons, withheld assets and unknown reuse mappings", () => {
  expect(() => index({ ...photo, season: "2026-26" })).toThrow();
  expect(() =>
    parseIndex({ version: 1, assets: [{ ...photo, display: false }] }, origin),
  ).toThrow();
  expect(resolveArt(index({ ...photo, team: 1 }), "portrait", subject)).toEqual(
    [],
  );
  expect(
    resolveArt(index({ ...photo, club: "UNK" }), "portrait", {
      ...subject,
      team: "UNK",
    }),
  ).toEqual([]);
});

it("checks the club even for timeless assets, conflicting player rows and reverse relocations", () => {
  const thunder = { ...photo, team: 1610612760, club: "OKC", season: "*" };
  const sonics = { ...thunder, season: "2007-08", club: "SEA" };
  const s = { person: photo.player, teamId: thunder.team };
  expect(
    resolveArt(index(thunder), "portrait", { ...s, season: "2007-08" }),
  ).toEqual([]);
  expect(
    resolveArt(index(thunder), "portrait", { ...s, season: "2025-26" }),
  ).toEqual(["12/1610612760/*/card"]);
  expect(
    resolveArt(index(sonics), "portrait", { ...s, season: "2025-26" }),
  ).toEqual([]);
  expect(
    sampleTeam([
      { row: { team_abbrs: ["PHI"], team_id: photo.team } },
      { row: { team_abbrs: ["PHI"], team_id: thunder.team } },
    ]),
  ).toBeUndefined();
  const row = rowArt(
    {
      team_abbrs: ["PHI"],
      team_id: thunder.team,
      player_id: photo.player,
    } as ResultRow,
    { season: subject.season, subject: "player" } as GameRequest,
  );
  expect(resolveArt(index(photo), "portrait", row)).toEqual([]);
  expect(resolveArt(index(thunder), "portrait", row)).toEqual([]);
});

it("can borrow an older logo and uniform inside their original era, never across its end", () => {
  const old = { ...photo, team: 1610612753, club: "ORL", season: "2023-24" };
  const recent = { ...old, season: "2025-26" };
  const collection = index(
    old,
    recent,
    { ...old, player: 0 },
    { ...recent, player: 0 },
  );
  const earlier = { ...subject, team: "ORL", season: "2024-25" };
  expect(resolveArt(collection, "portrait", earlier)).toEqual([
    "12/ORL/2023-24/card",
  ]);
  expect(resolveArt(collection, "mark", earlier)).toEqual([
    "0/ORL/2023-24/thumb",
  ]);
  expect(
    resolveArt(collection, "portrait", { ...earlier, season: "2026-27" }),
  ).toEqual(["12/ORL/2025-26/card"]);
  const spanning = { ...earlier, season: "2025-26", since: "2024-25" };
  for (const role of ["portrait", "mark"] as const)
    expect(resolveArt(collection, role, spanning)).toEqual([]);
  const bobcats = {
    ...photo,
    team: 1610612766,
    club: "CHA",
    season: "2012-13",
  };
  expect(
    resolveArt(index(bobcats), "portrait", {
      ...subject,
      team: "CHA",
      season: "2013-14",
    }),
  ).toHaveLength(1);
  expect(
    resolveArt(index(bobcats), "portrait", {
      ...subject,
      team: "CHA",
      season: "2014-15",
    }),
  ).toHaveLength(0);
});
