import type {
  Game,
  GameResult,
  Metric,
  Participant,
  Side,
  Step,
} from "../../api/search";
import { basketballNumber, gameStat } from "../../lib/resultDisplay";
import { gameCell, gameFields, gameLabel } from "./logs";

type Credit = { id: number; name: string; side: Side; stat: Metric };
function playerConditions(result: GameResult) {
  const fields = new Map<string, Credit>();
  function visit(step: Step) {
    if ("op" in step) step.conditions.forEach(visit);
    if (!("player_id" in step) || (step.state && step.state !== "with")) return;
    const id = step.player_id,
      side = step.side ?? "team";
    const name =
      result.identities?.players.find((p) => p.id === id)?.name ?? "#" + id;
    for (const c of step.conditions ?? [])
      if ("stat" in c) {
        const stat = c.stat;
        fields.set(["player", id, side, stat].join(":"), {
          id,
          side,
          name,
          stat,
        });
      }
  }
  result.request.steps.forEach(visit);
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
      !field.name.startsWith("#") &&
      field.name !== player.player_name)
  )
    return;
  return player;
}
function creditValue(g: Game, field: Credit) {
  const stats = credited(g, field)?.stats;
  if (!stats) return;
  if (field.stat === "minutes" && typeof stats.appearance_seconds === "number")
    return stats.appearance_seconds / 60;
  const value = stats[field.stat];
  if (typeof value === "number" && Number.isFinite(value)) return value;
}
function creditCell(g: Game, field: Credit) {
  const value = creditValue(g, field);
  if (value == null) return "—";
  if (field.stat === "minutes") return basketballNumber(value);
  if (field.stat === "double_double" || field.stat === "triple_double")
    return value === 1 ? "Yes" : value === 0 ? "No" : "—";
  return gameStat(field.stat, value);
}

export function playerProof(result: GameResult, g: Game, p: Participant) {
  return Array.from(playerConditions(result).values())
    .flatMap((field) => {
      if (credited(g, field) !== p) return [];
      const value = creditCell(g, field);
      if (value === "—") return [];
      if (value === "Yes" || value === "No")
        return [gameLabel(field.stat) + " " + value];
      return [value + " " + gameLabel(field.stat)];
    })
    .join(" · ");
}

const shortName = (name: string) =>
  name
    .trim()
    .replace(/ (Jr\.?|Sr\.?|II|III|IV|V)$/i, "")
    .split(" ")
    .at(-1)!;

// The visible log and the downloaded table share these keys, labels,
// cell values and sort inputs. Each player's columns stay distinct.
export function logColumns(
  result: GameResult | undefined,
  games: Game[],
  metric: string,
  columns?: string[],
  sort?: string,
  plotted = false,
) {
  const people = result ? playerConditions(result) : new Map<string, Credit>();
  const own = result
    ? gameFields(
        result,
        metric,
        columns,
        sort && !people.has(sort) ? sort : undefined,
      )
    : [...new Set([metric, ...(columns ?? [])])];
  const active = people.size > 0;
  const subject = (g: Game) => g.player_name || g.team_abbr;
  const primary =
    active && games.length
      ? games.every((g) => subject(g) === subject(games[0]))
        ? subject(games[0])
        : games[0].player_id
          ? "Player"
          : "Team"
      : "";
  const names = [
    ...new Set([primary, ...[...people.values()].map((p) => p.name)]),
  ];
  // A trend point represents the subject's plotted number, even if
  // the original record is qualified by a teammate's box score.
  const outcome =
    !plotted &&
    result &&
    (result.request.calculation === "record" ||
      result.request.metric === "win_pct" ||
      (result.request.calculation === "count" && !result.request.analysis));
  const paired =
    outcome && people.size === 1 && !columns
      ? [...people.values()][0].stat
      : undefined;
  if (paired && own.includes(paired))
    own.unshift(...own.splice(own.indexOf(paired), 1));
  const keys = active
    ? [
        ...(outcome ? [] : [metric]),
        ...people.keys(),
        ...own.filter((k) => outcome || k !== metric),
      ]
    : own;
  function field(key: string) {
    const person = people.get(key);
    const name = active ? (person?.name ?? primary) : "";
    const last = shortName(name);
    const owner = names.some((n) => n !== name && shortName(n) === last)
      ? name
      : last;
    const stat = person?.stat ?? key;
    const label = gameLabel(stat);
    return {
      stat,
      owner,
      label,
      title: [name, label].filter(Boolean).join(" "),
      featured: key === keys[0],
    };
  }
  const order = sort && people.get(sort);
  return {
    keys,
    field,
    compact: active && (outcome || people.size === 1) ? 2 : 3,
    sortValue: order ? (game: Game) => creditValue(game, order) : undefined,
    cell: (game: Game, key: string) => {
      const person = people.get(key);
      return person ? creditCell(game, person) : gameCell(game, key);
    },
  };
}
