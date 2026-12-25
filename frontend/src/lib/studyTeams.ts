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
