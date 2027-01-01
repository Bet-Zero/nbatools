import type { GameBox } from "../../api/client";
import { logPeriod } from "./appearance";
import { finalResult } from "./outcome";
import { shotCredit } from "../../lib/gameOrder";
import type { Game, GameResult, Step } from "../../api/search";
import {
  playerConditions,
  studyCredits,
  creditCell,
  creditValue,
} from "./playerCredits";
import { gameStat } from "../../lib/resultDisplay";
import {
  boxSide,
  conditionFields,
  gameCell,
  gameFields,
  gameLabel,
  logMetric,
} from "./logs";

// The linked box has already passed the edition, team, score and game
// checks in fetchBox. It can fill a team condition missing from a
// full-game drill. Never replace an explicit null, range or period line.
export function sideCredits(
  g: Game,
  q: {
    subject?: string;
    steps?: Step[];
    period?: string | null;
    basis?: string;
  },
  teams: GameBox["teams"],
) {
  const keys = conditionFields(q.steps, q.subject, q.period);
  const final =
    !q.period && !g.stats?.period && (!q.basis || q.basis === "game");
  return keys.flatMap((key) => {
    const side = boxSide(key);
    if (!side) return [];
    const team = !side.opponent;
    const id = team ? g.team_id : g.opponent_team_id;
    const abbr = team ? g.team_abbr : g.opponent_team_abbr;
    if (!abbr || !id || g.team_id === g.opponent_team_id) return [];
    const available = [key, key + "_min", key + "_max"].some((k) =>
      Object.hasOwn(g.stats ?? {}, k),
    );
    let cell = gameCell(g, key);
    if (!available && final && teams.length === 2) {
      const matching = teams.filter((t) => t.id === id && t.abbr === abbr);
      const stats = matching.length === 1 && matching[0].stats;
      if (stats) {
        const n = Object.hasOwn(stats, side.stat)
          ? stats[side.stat]
          : shotCredit(side.stat, (k) => stats[k])?.raw;
        if (typeof n === "number" && Number.isFinite(n))
          cell = gameStat(side.stat, n);
      }
    }
    return cell === "—"
      ? []
      : [{ key, text: abbr + " · " + cell + " " + gameLabel(side.stat) }];
  });
}

const shortName = (name: string) =>
  name
    .trim()
    .replace(/ (Jr\.?|Sr\.?|II|III|IV|V)$/i, "")
    .split(" ")
    .at(-1)!;

// The visible log and the downloaded table share these keys, labels,
// cell values and sort inputs. Each player's columns stay distinct.
// Opening the whole log and downloading its selected games use the same
// credited fields, including a count whose only measure is GP.
export function inspectionColumns(result: GameResult, games: Game[]) {
  return logColumns(result, games, logMetric(result));
}

export function logColumns(
  result: GameResult | undefined,
  games: Game[],
  metric: string,
  columns?: string[],
  sort?: string,
  plotted = false,
  stage?: {
    window?: { after?: Step[] };
    basis?: string;
    team_ids?: number[] | null;
    measures?: string[];
    period?: string | null;
    steps?: Step[];
    subject?: string;
    by?: string[];
  },
) {
  const { people, omitted } = result
    ? {
        people: playerConditions(result.request, result.identities),
        omitted: false,
      }
    : studyCredits(
        !plotted && !stage?.period && (!stage?.basis || stage.basis === "game")
          ? stage
          : undefined,
        games,
      );
  const teamOnly = omitted && stage?.subject === "team";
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
    (result
      ? result.request.calculation === "record" ||
        result.request.metric === "win_pct" ||
        (result.request.calculation === "count" && !result.request.analysis)
      : stage?.measures?.every((m) => m === "games" || finalResult(m)));
  const q = result?.request;
  const measures = q ? q.analysis?.measures : stage?.measures;
  const steps = (q ?? stage)?.steps ?? [];
  // A count of wins is verified by the final, not by the placeholder
  // scoring metric. A named threshold still needs its own box column.
  const counting = measures?.length
    ? measures.every((k) => k === "games")
    : q?.calculation === "count";
  const countsResults =
    counting &&
    steps.some((s) => "wl" in s) &&
    steps.every((s) => "wl" in s || "venue" in s);
  const finalOnly =
    !plotted &&
    (countsResults ||
      (measures?.length
        ? measures.some(finalResult) &&
          measures.every((k) => k === "games" || finalResult(k))
        : !!q && (finalResult(q.calculation) || q.metric === "win_pct")));
  const record = finalOnly && !active;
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
  const { title: period, code } = logPeriod(q?.period ?? stage?.period, games);
  // A player log can cross a trade. Only annotate individual games
  // with their own club. This flag never attributes a club to the
  // aggregate, and is determined before a venue or file selection.
  const player = games[0]?.player_id;
  const matchup =
    ((q ?? stage)?.subject === "team" && !(q ?? stage)?.team_ids?.length) ||
    (!!player &&
      (((q ?? stage)?.team_ids?.length ?? 0) > 1 ||
        !!result?.rows?.some(
          (r) => r.player_id === player && (r.team_abbrs?.length ?? 0) > 1,
        ) ||
        games.some(
          (g) => g.player_id === player && g.team_abbr !== games[0].team_abbr,
        )));
  const grouped = q ? q.group_by : stage?.by;
  const role =
    !plotted &&
    (q?.subject ?? stage?.subject) !== "team" &&
    (grouped === "role" ||
      (Array.isArray(grouped) && grouped.includes("role")) ||
      (q?.steps ?? stage?.steps)?.some(
        (s) => "field" in s && s.field === "role" && s.side !== "opponent",
      ));
  // A selection condition says why a game qualified. Only its individual
  // record says what was credited. Never fill a missing role from a filter.
  if (role && !keys.includes("role")) {
    const outputs = q?.analysis?.measures ?? stage?.measures ?? [];
    const n = outputs.filter((k) => k !== "games").length;
    keys.splice(Math.max(1, n) + people.size, 0, "role");
  }
  // A count has no primary box quantity. Highlight all its qualifying
  // credits together, never an arbitrary point total used for ordering.
  const conditions =
    counting && !active && !plotted
      ? conditionFields(
          steps,
          q?.subject ?? stage?.subject,
          q?.period ?? stage?.period,
        )
      : [];
  // A record needs the final, each test that explains inclusion and
  // the requested display columns. The other credits remain available
  // with More stats and in the unabridged data download.
  const tests =
    finalOnly &&
    conditionFields(
      [...steps, ...(stage?.window?.after ?? [])],
      q?.subject ?? stage?.subject,
      q?.period ?? stage?.period,
    );
  if (tests && (teamOnly || active)) {
    // Keep each requested player credit and the corresponding team or
    // player total separately named, even in an incomplete box.
    const requested = teamOnly ? playerConditions(stage) : people;
    tests.push(...people.keys(), ...[...requested.values()].map((p) => p.stat));
  }
  const recordKeys = tests
    ? keys.filter(
        (k) =>
          k === "role" ||
          k === "period_result" ||
          tests.includes(k) ||
          (result && columns?.includes(k)) ||
          k === sort,
      )
    : undefined;
  const featured = (key: string) =>
    record
      ? key === "Result"
      : conditions.length
        ? conditions.includes(key)
        : key === keys[0];
  function field(key: string) {
    const person = people.get(key);
    const side = !person && boxSide(key);
    if (side)
      return {
        stat: side.stat,
        owner: side.name,
        label: gameLabel(side.stat),
        title: gameLabel(key),
        featured: featured(key),
      };
    const name = active
      ? (person?.name ?? primary)
      : teamOnly && keys.includes(key)
        ? "Team"
        : "";
    const last = shortName(name);
    const owner = names.some((n) => n !== name && shortName(n) === last)
      ? name
      : last;
    const stat = person?.stat ?? key;
    const label = stat === "period_result" && code ? code : gameLabel(stat);
    return {
      stat,
      owner,
      label,
      title: [name, label].filter(Boolean).join(" "),
      featured: featured(key),
    };
  }
  const order = sort && people.get(sort);
  return {
    keys,
    recordKeys,
    teamOnly,
    matchup,
    period,
    unavailable: keys
      .filter((k) => boxSide(k) && games.some((g) => gameCell(g, k) === "—"))
      .map(gameLabel),
    field,
    compact:
      active && (outcome || people.size === 1)
        ? 2
        : stage && keys[3] === "minutes"
          ? 4
          : 3,
    sortValue: order ? (game: Game) => creditValue(game, order) : undefined,
    cell: (game: Game, key: string) => {
      const person = people.get(key);
      return person ? creditCell(game, person) : gameCell(game, key);
    },
  };
}
