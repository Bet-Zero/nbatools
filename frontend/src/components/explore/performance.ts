import { selectionTitle } from "../../lib/search";
import type { Performance } from "../../api/search";
import {
  validDate,
  shortDate,
  withinSeasons,
  dateSpan,
} from "../../lib/displayDates";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import { matchesClub } from "../../lib/artworkEras";
import type { Sample, Scope } from "./answer";
import { plural } from "../../lib/resultDisplay";

// A high grouped by game names the performer, not the game ID. That
// identity is for the example only. Drills retain the entire original group.
export function gameActor(p: Performance | undefined, q: Scope) {
  if (!p) return;
  const id = q.subject === "team" ? p.team_id : p.player_id;
  const name =
    q.subject === "team"
      ? teamSubject(id, p.team_abbr, {
          season: p.season,
          season_type: q.season_type,
        })
      : p.player_name;
  if (!id || !name) return;
  const art = matchesClub(p.team_id, p.team_abbr)
    ? {
        season: p.season,
        team: p.team_abbr,
        teamId: p.team_id,
        person: p.player_id,
      }
    : { person: p.player_id };
  return { id, name, art };
}
/** The selected event must be the same from both teams’ perspectives.
 * A multigame filter that happens to leave one result is not a fixture. */
export function sharedFixture(rows: Sample[]) {
  const first = rows[0]?.performance;
  if (
    !first ||
    !rows.every(
      ({ performance: p }) =>
        p &&
        p.game_date === first.game_date &&
        p.game_id === first.game_id &&
        (p.team_id === first.team_id
          ? p.team_abbr === first.team_abbr &&
            p.opponent_team_id === first.opponent_team_id &&
            p.opponent_team_abbr === first.opponent_team_abbr &&
            p.wl === first.wl
          : p.team_id === first.opponent_team_id &&
            p.team_abbr === first.opponent_team_abbr &&
            p.opponent_team_id === first.team_id &&
            p.opponent_team_abbr === first.team_abbr &&
            p.wl !== first.wl),
    )
  )
    return;
  return (
    [first.team_abbr, first.opponent_team_abbr].sort().join(" vs ") +
    " · " +
    shortDate(first.game_date)
  );
}

export function selectedGames(a: import("./answer").Facts) {
  const ids = a.scope?.game_ids;
  if (!ids?.length) return;
  const x = a.rows[0];
  if (
    ids.length === 1 &&
    x &&
    a.rows.length === 1 &&
    a.purpose === "single" &&
    x.games === 1 &&
    x.performance &&
    !x.performance.calculation
  )
    return performanceLabel(x, false, !!a.period);
  const label = selectionTitle(ids);
  // The explicit selection precedes every appearance or shot filter.
  // A drill, a period or a page may contain only part of it.
  const fixtures = a.source.identities?.games;
  const scope = a.scope;
  if (!scope || !Array.isArray(fixtures)) return label;
  const selected = new Set(ids);
  const matches = fixtures.filter((g) => selected.has(g?.id));
  if (
    matches.length !== ids.length ||
    new Set(matches.map((g) => g.id)).size !== ids.length ||
    matches.some(
      (g) =>
        !validDate(g.date) ||
        (a.coverage.cutoff && g.date > a.coverage.cutoff) ||
        !withinSeasons(scope, g.season) ||
        ![
          g.season.slice(0, 4),
          String(Number(g.season.slice(0, 4)) + 1),
        ].includes(g.date.slice(0, 4)) ||
        !Array.isArray(g.clubs) ||
        g.clubs.length !== 2 ||
        g.clubs[0] === g.clubs[1] ||
        !g.clubs.every(
          (c) => typeof c === "string" && /^[A-Z0-9]{2,3}$/.test(c),
        ),
    )
  )
    return label;
  matches.sort((a, b) => a.date.localeCompare(b.date));
  const first = matches[0].date,
    last = matches.at(-1)!.date;
  const range = label + " · ";
  if (matches.length > 3) return range + dateSpan(first, last);
  const singleSeason = scope.season === (scope.end_season ?? scope.season);
  const date = (v: string) =>
    singleSeason ? shortDate(v).replace(/, \d{4}$/, "") : shortDate(v);
  const opponents = matches.map((g) => g.clubs.join(" vs "));
  if (new Set(opponents).size === 1)
    return (
      range +
      opponents[0] +
      " (" +
      matches.map((g) => date(g.date)).join(", ") +
      ")"
    );
  return (
    range +
    matches.map((g, i) => opponents[i] + " (" + date(g.date) + ")").join(" · ")
  );
}

export function performanceLabel(x: Sample, byGame = false, period = false) {
  const p = x.performance;
  if (!p) return;
  return [
    p.matches &&
      p.matches > 1 &&
      (p.calculation
        ? "One of " +
          plural(p.matches, byGame ? "performance" : "game") +
          " tied for the " +
          p.calculation
        : "One of " + plural(p.matches, byGame ? "performance" : "game")),
    shortDate(p.game_date),
    (period
      ? p.wl === "W"
        ? "Full-game win"
        : "Full-game loss"
      : p.wl === "W"
        ? "Win"
        : "Loss") +
      " vs " +
      p.opponent_team_abbr,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** A game-only key can pool several players. Keep it distinct from
 * a player-game or team-game key, even when this page has only solos. */
export function fixtureLabel(
  x: Sample,
  a: import("./answer").Facts,
  pooled: boolean,
  attributes?: string,
) {
  const { row, performance: p, groups: g } = x;
  const game = g.game ?? p?.game_id;
  const date = x.dates?.[0];
  if (
    !date ||
    !validDate(date) ||
    date !== x.dates?.[1] ||
    !/^\d{10}$/.test(String(game)) ||
    (a.scope?.game_ids?.length && !a.scope.game_ids.includes(String(game))) ||
    (p && p.calculation) ||
    (!p && row.performance) ||
    ("sample" in row &&
      (row.sample.games !== 1 || row.game_ids.some((id) => id !== game)))
  )
    return;
  if (pooled && x.games && x.games > 1) {
    if (
      !("sample" in row) ||
      p ||
      x.games > a.ids.length ||
      (a.subject === "player" && row.sample.players !== x.games)
    )
      return;
    if (a.subject === "team") {
      const teams = row.team_abbrs ?? [];
      if (
        !a.scope ||
        x.games !== 2 ||
        row.sample.team_games !== 2 ||
        row.sample.wins !== 1 ||
        row.sample.losses !== 1 ||
        teams.length !== 2 ||
        teams[0] === teams[1] ||
        !teams.every((abbr) =>
          a.ids.some((id) =>
            studyTeam(id, a.scope!)?.split("/").includes(abbr),
          ),
        )
      )
        return;
    }
    return {
      label: [
        shortDate(date),
        row.team_abbrs?.join(" / "),
        a.subject === "player" && plural(x.games, "player"),
      ]
        .filter(Boolean)
        .join(" · "),
    };
  }
  if (
    !p ||
    !x.id ||
    !x.name ||
    x.games !== 1 ||
    (a.ids.length && !a.ids.includes(x.id))
  )
    return;
  const named = a.identities?.[
    a.subject === "player" ? "players" : "teams"
  ].find((i) => i.id === x.id);
  if (named && a.subject === "player" && x.name !== named.name) return;
  const part = [performanceLabel(x, false, !!a.period), attributes]
    .filter(Boolean)
    .join(" · ");
  return { part, label: x.name + " · " + part };
}
