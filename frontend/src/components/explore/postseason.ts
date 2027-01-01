import { contexts, type Game } from "../../api/search";
import { groupSeason } from "../../lib/displayDates";
import { studyTeam } from "../../lib/studyTeams";
import type { Facts, Sample } from "./answer";

const rounds: readonly string[] = contexts.round.values;

// The competition key is built before sample selection. It is not a
// label from a row or a team inferred from the first page of evidence.
export function postseason(a: Facts, x: Sample, key: "round" | "series") {
  const q = a.scope;
  const v = x.groups[key];
  if (!q || q.season_type !== "Playoffs" || typeof v !== "string") return;
  if (key === "round") {
    const order = rounds.indexOf(v);
    if (order >= 0) return { order, label: v };
    return;
  }
  const [year, round, clubs, extra] = v.split(" · ");
  const n = rounds.indexOf(round);
  if (
    n < 0 ||
    extra != null ||
    !x.dates ||
    !year ||
    groupSeason(q, year, ...x.dates) !== year ||
    !clubs
  )
    return;
  const pair = clubs.split(" vs ");
  if (
    pair.length !== 2 ||
    pair[0] === pair[1] ||
    !pair.every((k) => /^[A-Z]{2,4}$/.test(k))
  )
    return;
  const who = x.row.club;
  const team =
    a.subject === "team" && x.id
      ? studyTeam(x.id, { season: year, season_type: q.season_type })
      : undefined;
  if (
    (who &&
      (!pair.includes(who.team_abbr) ||
        who.first_season !== year ||
        who.last_season !== year)) ||
    (team && !pair.includes(team)) ||
    (x.groups.round && x.groups.round !== round) ||
    (x.groups.season && x.groups.season !== year)
  )
    return;
  const multi = q.end_season && q.end_season !== q.season;
  return {
    order: Number(year.slice(0, 4)) * rounds.length + n,
    label: [multi && year.replace("-", "–"), round, clubs]
      .filter(Boolean)
      .join(" · "),
  };
}

export function matchesSeries(g: Game, series: unknown) {
  const { season, round } = g.stats ?? {};
  if (
    !season ||
    !round ||
    !g.team_abbr ||
    !g.opponent_team_abbr ||
    !g.team_id ||
    !g.opponent_team_id ||
    g.team_id === g.opponent_team_id
  )
    return false;
  const clubs = [g.team_abbr, g.opponent_team_abbr];
  if (g.team_id > g.opponent_team_id) clubs.reverse();
  return series === [season, round, clubs.join(" vs ")].join(" · ");
}
