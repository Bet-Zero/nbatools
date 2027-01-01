import type { GameResult, SampleClub } from "../api/search";
import { withinSeasons } from "./displayDates";
import type { Source } from "../api/study";

// Display only. The study contract can omit team labels from aggregate
// rows. These public franchise IDs and historical aliases mirror
// data/identity/alignment.py and interpretation/subjects.py. Never use
// this fallback for request resolution, player identity or artwork.
const franchises: Record<number, string> = {
  1610612737: "ATL",
  1610612738: "BOS",
  1610612739: "CLE",
  1610612740: "NOP",
  1610612741: "CHI",
  1610612742: "DAL",
  1610612743: "DEN",
  1610612744: "GSW",
  1610612745: "HOU",
  1610612746: "LAC",
  1610612747: "LAL",
  1610612748: "MIA",
  1610612749: "MIL",
  1610612750: "MIN",
  1610612751: "BKN",
  1610612752: "NYK",
  1610612753: "ORL",
  1610612754: "IND",
  1610612755: "PHI",
  1610612756: "PHX",
  1610612757: "POR",
  1610612758: "SAC",
  1610612759: "SAS",
  1610612760: "OKC",
  1610612761: "TOR",
  1610612762: "UTA",
  1610612763: "MEM",
  1610612764: "WAS",
  1610612765: "DET",
  1610612766: "CHA",
};
function code(club: string, year: number) {
  if (club === "OKC" && year < 2008) return "SEA";
  if (club === "BKN" && year < 2012) return "NJN";
  if (club === "MEM" && year < 2001) return "VAN";
  if (club === "CHA" && year < 2002) return "CHH";
  if (club === "CHA" && year < 2004) return;
  if (club === "NOP" && year < 2002) return;
  if (club === "NOP" && (year === 2005 || year === 2006)) return "NOK";
  if (club === "NOP" && year < 2013) return "NOH";
  return club;
}
export function studyTeam(id: number, source: Source) {
  const club = franchises[id];
  if (
    typeof source.season !== "string" ||
    (source.end_season != null && typeof source.end_season !== "string")
  )
    return;
  const first = Number(source.season.slice(0, 4)),
    last = Number((source.end_season ?? source.season).slice(0, 4));
  if (!club || first < 1996 || last < first || last > 9999) return;
  const names = new Set<string>();
  for (let year = first; year <= last; year++) {
    const label = code(club, year);
    if (label) names.add(label);
  }
  return [...names].join("/") || undefined;
}

// Full team subjects sometimes arrive as an abbreviation only. Expand
// a verified ID and code for the seasons with these names. This table
// supplies no roster, portrait or membership evidence.
const names: Record<string, string> = {
  ATL: "Atlanta Hawks",
  BOS: "Boston Celtics",
  BKN: "Brooklyn Nets",
  CHA: "Charlotte Hornets",
  CHI: "Chicago Bulls",
  CLE: "Cleveland Cavaliers",
  DAL: "Dallas Mavericks",
  DEN: "Denver Nuggets",
  DET: "Detroit Pistons",
  GSW: "Golden State Warriors",
  HOU: "Houston Rockets",
  IND: "Indiana Pacers",
  LAC: "LA Clippers",
  LAL: "Los Angeles Lakers",
  MEM: "Memphis Grizzlies",
  MIA: "Miami Heat",
  MIL: "Milwaukee Bucks",
  MIN: "Minnesota Timberwolves",
  NOP: "New Orleans Pelicans",
  NYK: "New York Knicks",
  OKC: "Oklahoma City Thunder",
  ORL: "Orlando Magic",
  PHI: "Philadelphia 76ers",
  PHX: "Phoenix Suns",
  POR: "Portland Trail Blazers",
  SAC: "Sacramento Kings",
  SAS: "San Antonio Spurs",
  TOR: "Toronto Raptors",
  UTA: "Utah Jazz",
  WAS: "Washington Wizards",
};
export function teamSubject(id: unknown, label: string, source: Source) {
  if (
    typeof source.season !== "string" ||
    (source.end_season != null && typeof source.end_season !== "string")
  )
    return label;
  const first = Number(source.season.slice(0, 4)),
    last = Number((source.end_season ?? source.season).slice(0, 4));
  if (
    typeof id !== "number" ||
    !(first >= 2014 && last <= 2026 && last >= first) ||
    franchises[id] !== label
  )
    return label;
  return label === "LAC" && first === 2014
    ? "Los Angeles Clippers"
    : (names[label] ?? label);
}

// A lookup name can describe only the last season. A named filter may
// cover more than one city, even if this page shows a single season.
// These codes describe the sample. Never use them to authorize artwork.
export function historicalTeam(id: unknown, q: Source, clubs?: SampleClub[]) {
  if (typeof id !== "number" || !q.end_season || q.season === q.end_season)
    return;
  const span = studyTeam(id, q);
  if (!span) return;
  const crosses = (year: number) =>
    Number(q.season.slice(0, 4)) < year &&
    Number(q.end_season!.slice(0, 4)) >= year;
  if (
    !span.includes("/") &&
    !(span === "CHA" && crosses(2014)) &&
    !(span === "WAS" && crosses(1997))
  )
    return;
  const found = clubs?.filter((c) => c.team_id === id);
  if (!found?.length) return span;
  const codes = found.map((c) => c.team_abbr);
  if (
    new Set(codes).size !== found.length ||
    found.some(
      (c, i) =>
        !withinSeasons(q, c.first_season) ||
        !withinSeasons(q, c.last_season) ||
        c.first_season > c.last_season ||
        (i > 0 && found[i - 1].first_season >= c.first_season) ||
        ![c.first_season, c.last_season].every(
          (season) =>
            studyTeam(id, { season, season_type: q.season_type }) ===
            c.team_abbr,
        ),
    )
  )
    return span;
  return codes.join("/");
}

export function seasonDirectory(
  q: Source | undefined,
  names: GameResult["identities"],
  clubs?: SampleClub[],
) {
  if (!q?.end_season || !names?.teams.length) return names;
  return {
    ...names,
    teams: names.teams.map((t) => {
      const label = historicalTeam(t.id, q, clubs);
      return label ? { id: t.id, name: label, abbr: label } : t;
    }),
  };
}
