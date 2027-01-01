import { seasonStart } from "./displayDates";
export { seasonStart };
// Each year starts a separate reviewed window. Keep the starts in ascending
// order. Some franchises retain their NBA id or even their abbreviation
// through a rebrand. A logo revision need not invalidate the uniform.
type Era = {
  team: number;
  portrait: number[];
  mark: number[];
  through?: number;
};

// NBA ids follow data/identity/alignment.py. Keep the upper bound explicit:
// review new branding before lending art to or from another season.
const reviewedThrough = 2026;
const eras: Record<string, Era> = {
  ATL: { team: 1610612737, portrait: [2020], mark: [2020] },
  BKN: { team: 1610612751, portrait: [2012], mark: [2012, 2024] },
  BOS: { team: 1610612738, portrait: [1996], mark: [1996] },
  CHA: { team: 1610612766, portrait: [2012, 2014], mark: [2012, 2014] },
  CHI: { team: 1610612741, portrait: [1996], mark: [1996] },
  CLE: { team: 1610612739, portrait: [2022], mark: [2022] },
  DAL: { team: 1610612742, portrait: [2001], mark: [2017] },
  DEN: { team: 1610612743, portrait: [2018], mark: [2018] },
  DET: { team: 1610612765, portrait: [2001], mark: [2017] },
  GSW: { team: 1610612744, portrait: [2010], mark: [2019] },
  HOU: { team: 1610612745, portrait: [2019, 2026], mark: [2019, 2026] },
  IND: { team: 1610612754, portrait: [2017], mark: [2017] },
  LAC: { team: 1610612746, portrait: [2015, 2024], mark: [2015, 2024] },
  LAL: { team: 1610612747, portrait: [2018], mark: [2001] },
  MEM: { team: 1610612763, portrait: [2018], mark: [2018] },
  MIA: { team: 1610612748, portrait: [1999], mark: [1999] },
  MIL: { team: 1610612749, portrait: [2015], mark: [2015] },
  MIN: { team: 1610612750, portrait: [2017], mark: [2017, 2026] },
  NOP: { team: 1610612740, portrait: [2013], mark: [2013, 2026] },
  NYK: { team: 1610612752, portrait: [2012], mark: [2011] },
  OKC: { team: 1610612760, portrait: [2008], mark: [2008] },
  ORL: { team: 1610612753, portrait: [2010, 2025], mark: [2010, 2025] },
  PHI: { team: 1610612755, portrait: [2009, 2015], mark: [2009, 2015] },
  PHX: { team: 1610612756, portrait: [2013], mark: [2013] },
  POR: { team: 1610612757, portrait: [2017], mark: [2017] },
  SAC: { team: 1610612758, portrait: [2016], mark: [2016] },
  SAS: { team: 1610612759, portrait: [1996], mark: [2017] },
  TOR: { team: 1610612761, portrait: [2020], mark: [2020] },
  UTA: { team: 1610612762, portrait: [2022, 2025], mark: [2022, 2025] },
  WAS: { team: 1610612764, portrait: [2011], mark: [2015] },
  CHH: { team: 1610612766, portrait: [1996], mark: [1996], through: 2001 },
  NOH: { team: 1610612740, portrait: [2008], mark: [2008], through: 2012 },
  NOK: { team: 1610612740, portrait: [2005], mark: [2005], through: 2006 },
  VAN: { team: 1610612763, portrait: [1996], mark: [1996], through: 2000 },
  NJN: { team: 1610612751, portrait: [1997], mark: [1997], through: 2011 },
  SEA: { team: 1610612760, portrait: [2001], mark: [2001], through: 2007 },
};

export function matchesClub(team: number, club: string) {
  return eras[club]?.team === team;
}

// Preserve genuine multi-club lists (including historical abbreviations).
// An explicit single-club proof must agree with all supplied labels.
export function sampleClubs(row: {
  team_abbrs?: string[] | null;
  team_id?: number | null;
  sample?: { teams?: number };
  club?: import("../api/search").SampleClub | null;
}) {
  const codes = row.team_abbrs ?? [];
  const club = row.club;
  if (
    club &&
    ((row.team_id != null && row.team_id !== club.team_id) ||
      (row.sample?.teams != null && row.sample.teams !== 1) ||
      codes.some((code) => code !== club.team_abbr))
  )
    return [];
  if (codes.length === 1 && (row.sample?.teams ?? 0) > 1) return [];
  return codes;
}

// When the sample itself fixes one franchise, use only a uniquely
// reviewed identity for that season. This supplies no roster evidence.
export function reviewedClub(team: number, season: string) {
  const year = seasonStart(season);
  if (year == null) return;
  const active = Object.keys(eras).filter((code) => {
    const era = eras[code];
    return (
      era.team === team &&
      Math.min(era.portrait[0], era.mark[0]) <= year &&
      year <= (era.through ?? reviewedThrough)
    );
  });
  return active.length === 1 ? active[0] : undefined;
}

type Role = "portrait" | "mark";

// A wildcard has no source year to place in an older window.
export function inLatestEra(club: string, year: number, kind: Role) {
  const era = eras[club];
  return (
    !!era &&
    year >= era[kind].at(-1)! &&
    year <= (era.through ?? reviewedThrough)
  );
}

export function sameEra(
  team: number,
  club: string,
  from: number,
  to: number,
  kind: Role,
) {
  const era = eras[club];
  const later = Math.max(from, to);
  if (!matchesClub(team, club) || later > (era.through ?? reviewedThrough))
    return false;
  const start = era[kind].findLast((year) => year <= later);
  return start !== undefined && Math.min(from, to) >= start;
}
