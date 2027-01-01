import { playerName } from "../../lib/search";
import type {
  Game,
  GameResult,
  Metric,
  Participant,
  Side,
  Step,
  BoxStats,
} from "../../api/search";
import type { GameBox } from "../../api/client";
import { basketballNumber, gameStat } from "../../lib/resultDisplay";
import { gameLabel } from "./logs";

type Conditions = {
  steps?: Step[];
  window?: { after?: Step[] };
  period?: string | null;
  basis?: string;
};
type Credit = {
  id: number;
  name: string;
  expected?: string;
  side: Side;
  stat: Metric;
};
export function playerConditions(
  q?: Conditions,
  identities?: GameResult["identities"],
) {
  const fields = new Map<string, Credit>();
  function visit(step: Step) {
    if ("op" in step) step.conditions.forEach(visit);
    if (!("player_id" in step) || (step.state && step.state !== "with")) return;
    const id = step.player_id,
      side = step.side ?? "team";
    const name = playerName(identities, id);
    for (const c of step.conditions ?? [])
      if ("stat" in c) {
        const stat = c.stat;
        fields.set(["player", id, side, stat].join(":"), {
          id,
          side,
          name:
            name ??
            (side === "opponent" ? "Selected opponent" : "Selected player"),
          expected: name,
          stat,
        });
      }
  }
  q?.steps?.forEach(visit);
  q?.window?.after?.forEach(visit);
  return fields;
}

// A named player can be on either side or have ambiguous participation.
// Never borrow a team value or an appearance for the opposite club.
function credited(g: Game, field: Credit) {
  const matches = g.participants?.filter(
    (p) => p.side === field.side && p.player_id === field.id,
  );
  const player = matches?.length === 1 ? matches[0] : undefined;
  const club = field.side === "team" ? g.team_abbr : g.opponent_team_abbr;
  if (
    !player ||
    player.participation !== "played" ||
    !club ||
    player.appearance_team_abbr !== club ||
    (player.player_name &&
      field.expected &&
      field.expected !== player.player_name)
  )
    return;
  return player;
}
export function creditValue(g: Game, field: Credit) {
  return recorded(credited(g, field)?.stats, field);
}

function recorded(stats: BoxStats | undefined, field: Credit) {
  if (!stats) return;
  if (
    field.stat === "minutes" &&
    typeof stats.appearance_seconds === "number" &&
    Number.isFinite(stats.appearance_seconds) &&
    stats.appearance_seconds >= 0
  )
    return stats.appearance_seconds / 60;
  const value = stats[field.stat];
  if (typeof value === "number" && Number.isFinite(value)) return value;
}
export function creditCell(g: Game, field: Credit) {
  return creditText(creditValue(g, field), field);
}

function creditText(value: number | undefined, field: Credit) {
  if (value == null) return "—";
  if (field.stat === "minutes") return basketballNumber(value);
  if (field.stat === "double_double" || field.stat === "triple_double")
    return value === 1 ? "Yes" : value === 0 ? "No" : "—";
  return gameStat(field.stat, value);
}

function proof(fields: Credit[], read: (field: Credit) => string | undefined) {
  return fields
    .flatMap((field) => {
      const value = read(field);
      if (!value || value === "—") return [];
      if (field.stat === "double_double" || field.stat === "triple_double")
        return [gameLabel(field.stat) + " " + value];
      return [value + " " + gameLabel(field.stat)];
    })
    .join(" · ");
}

// Use only explicit per-game credits for a qualifying player in the
// log. Study games can omit participants while still carrying team totals.
export function studyCredits(q: Conditions | undefined, games: Game[]) {
  const people = playerConditions(q);
  const needed = people.size > 0;
  for (const [key, field] of people) {
    const observed = new Set<string>();
    let any = false;
    for (const g of games) {
      const p = credited(g, field);
      if (!p) continue;
      any = true;
      if (p.player_name) observed.add(p.player_name);
    }
    if (!any || observed.size > 1) people.delete(key);
    else if (observed.size === 1)
      field.expected = field.name = [...observed][0];
  }
  return { people, omitted: needed && !people.size };
}

// Only the already verified full-game box can fill the explanation
// when a study omits a participant. Never override a participation
// record or treat a box total as a period, threshold or team credit.
export function conditionProof(
  g: Game,
  q: Conditions,
  teams: GameBox["teams"],
  result?: GameResult,
) {
  const fields = [...playerConditions(q, result?.identities).values()];
  const final =
    !q.period && !g.stats?.period && (!q.basis || q.basis === "game");
  const extra: string[] = [];
  if (
    !result &&
    final &&
    fields.length &&
    teams.length === 2 &&
    g.team_id !== g.opponent_team_id
  ) {
    const byId = teams.flatMap((team) =>
      team.players.map((player) => ({ team, player })),
    );
    for (const id of new Set(fields.map((f) => f.id))) {
      if (g.participants?.some((p) => p.player_id === id)) continue;
      const roster = byId.filter(({ player }) => player.id === id);
      if (roster.length !== 1) continue;
      const [{ team, player }] = roster;
      if (
        player.participation !== "played" ||
        player.side_disputed ||
        !player.name
      )
        continue;
      const own = team.id === g.team_id && team.abbr === g.team_abbr;
      const other =
        team.id === g.opponent_team_id && team.abbr === g.opponent_team_abbr;
      if (!own && !other) continue;
      const text = proof(fields, (field) =>
        field.side === (own ? "team" : "opponent") && field.id === id
          ? creditText(recorded(player.stats, field), field)
          : undefined,
      );
      if (text) extra.push(player.name + " · " + team.abbr + " · " + text);
    }
  }
  return {
    extra,
    forPlayer: (p: Participant) =>
      result || final
        ? proof(fields, (field) =>
            credited(g, field) === p ? creditCell(g, field) : undefined,
          )
        : "",
  };
}
