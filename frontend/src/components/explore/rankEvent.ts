import { groupLabels } from "../../lib/search";
import { columnHeading } from "./answerMeasures";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import { fullScore } from "../../lib/scoreField";
import type { Facts, Sample } from "./answer";
import { nouns, sampleLine, volumePhrase } from "./linePhrase";
import { consistentGroup } from "../../lib/performance";
import { sampleCategory } from "./groupAxes";
import { gameOpponent } from "../../lib/datedCredits";
import { rankedUnit } from "./rankIntent";
import { shortDate } from "../../lib/displayDates";
import { periodName } from "./gameScope";
import { gameDetails } from "./groupFinding";

// Team and opponent are properties of a performance, not new candidates
// for the ranking. Prove that identity using the source keys, never a
// formatted label, a sorted row number or a record loaded by opening a log.
// This only identifies a game. rankOrder proves eligibility and position.
export function fixtureEvidence(a: Facts) {
  const {
    by,
    subject,
    period,
    measures: [c],
  } = a;
  // A high or low identifies a performer via the engine mark even
  // when the game contributes several groups (e.g. starters and reserves).
  const individualGame = !!c?.extreme && !by.includes(subject);
  const parts = by.filter(
    (k) => k !== subject && !["game", "team", "opponent"].includes(k),
  );
  if (
    !c ||
    !a.scope ||
    (!by.includes("game") && a.scope.game_ids?.length !== 1) ||
    by.length !== new Set(by).size ||
    (!individualGame && !by.includes(subject)) ||
    (subject === "team" && by.includes("role")) ||
    period === "quarters" ||
    period === "halves"
  )
    return;
  const team = subject === "team";
  // A club filter narrows the appearances, not the field to the
  // featured player. Use the request even if one player sweeps the page.
  const q = a.scope;
  const clubs = !team && !a.ids.length ? q.team_ids : undefined;
  const clubNames = clubs?.map((id) => {
    const code = studyTeam(id, q);
    return code && (clubs.length === 1 ? teamSubject(id, code, q) : code);
  });
  const roster =
    clubNames?.length && clubNames.every((name): name is string => !!name)
      ? new Intl.ListFormat("en").format(clubNames) + " players"
      : undefined;
  const details = new Map<Sample, ReturnType<typeof performance>>();
  for (const x of a.rows) {
    const { groups: g, dates, ids, row } = x;
    const teamId =
      g.team ??
      x.performance?.team_id ??
      ("sample" in row ? row.team_id : undefined);
    const game = g.game ?? x.performance?.game_id;
    const attributes = parts.map((k) => sampleCategory(a, x, k));
    if (
      !game ||
      attributes.some((label) => !label) ||
      (q.game_ids?.length &&
        (!x.performance || !q.game_ids.includes(String(game)))) ||
      (row.performance && !x.performance) ||
      ("sample" in row && !consistentGroup(row)) ||
      (individualGame
        ? !x.performance?.calculation
        : g[subject] !== x.id || x.games !== 1) ||
      !dates ||
      dates[0] !== dates[1] ||
      ("sample" in row &&
        (row.sample.games !== 1 ||
          (individualGame
            ? !ids?.length || ids.some((id) => id !== game)
            : ids?.length !== 1 || ids[0] !== game))) ||
      by.some((k) => g[k] == null) ||
      (clubs?.length && teamId != null && !clubs.includes(Number(teamId))) ||
      (g.team != null &&
        (g.team === g.opponent ||
          ("sample" in row && row.team_id != null && row.team_id !== g.team)))
    )
      return;
    details.set(
      x,
      performance(
        a,
        x,
        attributes.filter(
          (label, i): label is string =>
            !!label &&
            !["season", "month", "decade"].includes(parts[i]) &&
            (parts[i] !== "outcome" || !x.performance),
        ),
      ),
    );
  }
  return { details, roster, team, parts, period };
}
export function performanceBoard(a: Facts) {
  const field = fixtureEvidence(a);
  if (!field) return;
  const { details, roster, team, parts, period } = field;
  const [c] = a.measures;
  const part = period && !fullScore(c.metric) ? periodName[period] : undefined;
  const unit = rankedUnit(c);
  const prefix = part ? part[0].toUpperCase() + part.slice(1) : "Single-game";
  const highest = a.rank === "desc";
  const noun = c.basis === "total" && !c.derived ? nouns[c.metric] : undefined;
  const tag =
    part && noun
      ? (highest ? "Most " : "Fewest ") + part + " " + noun
      : (highest ? "Highest " : "Lowest ") +
        (part ? part + " " + unit : "single game");
  const titles = new Map(
    a.measures.map((m) => [
      m.key,
      (period &&
      !fullScore(m.metric) &&
      !m.outcome &&
      !m.perMinutes &&
      m.basis !== "average"
        ? period + " "
        : "") + (m.extreme ? columnHeading(m) : rankedUnit(m)),
    ]),
  );
  const category = parts.length
    ? "By game and " +
      new Intl.ListFormat("en").format(
        parts.map((k) => (k === "outcome" ? "result" : k)),
      )
    : undefined;
  const population = roster
    ? "Among " + roster
    : !a.ids.length
      ? team
        ? "Across teams"
        : "Across players"
      : undefined;
  return {
    category,
    tag,
    roster,
    population: [category, population].filter(Boolean).join(" · ") || undefined,
    heading: [
      highest
        ? prefix + " " + unit + " rankings"
        : "Lowest " + (part ?? "single-game") + " " + unit,
      category,
      roster,
    ]
      .filter(Boolean)
      .join(" · "),
    subject: (team ? "Team" : "Player") + " · " + groupLabels.game,
    cue: "Select a performance for game details",
    unit,
    titles,
    get: (x: Sample) => details.get(x)!,
    identify: (row: Sample["row"]) => {
      const x = a.locate(row);
      return x && details.get(x);
    },
  };
}

function performance(a: Facts, x: Sample, attributes: string[]) {
  const { row } = x;
  const game =
    !("view" in a.source) && "sample" in row
      ? gameDetails(a.source, row)
      : undefined;
  const opponentId =
    x.performance?.opponent_team_id ??
    x.groups.opponent ??
    (a.scope?.opponent_ids?.length === 1 ? a.scope.opponent_ids[0] : undefined);
  const opponent =
    a.scope &&
    gameOpponent(
      opponentId,
      a.scope,
      x.performance?.opponent_team_abbr ??
        ("keys" in row ? row.labels.opponent : game?.opponent),
    );
  const result = x.performance?.wl ?? game?.result;
  const date = shortDate(x.dates![0]);
  const club = x.art.team;
  const team = a.subject === "team";
  const outcome = result === "W" ? "Win" : result === "L" ? "Loss" : undefined;
  const where = [!team && club, opponent && "vs " + opponent]
    .filter(Boolean)
    .join(" ");
  const status =
    outcome && (a.period ? "Full-game " + outcome.toLowerCase() : outcome);
  const attributesLine = [
    ...attributes,
    x.performance?.matches &&
      x.performance.matches > 1 &&
      "One of " + x.performance.matches + " tied",
  ]
    .filter(Boolean)
    .join(" · ");
  const when = [date, status, attributesLine].filter(Boolean).join(" · ");
  const who = team && club ? club : x.name;
  const name = [who, where].filter(Boolean).join(team ? " " : " · ");
  return {
    kind: "game" as const,
    attributesLine,
    day: x.dates![0],
    date,
    status,
    opponent,
    result,
    name,
    when,
    label: name + " · " + when,
    cell: name + "\n" + when,
    game: [where, when].filter(Boolean).join(" · "),
  };
}

export function gameEnding(
  date: string,
  opponent?: string,
  result?: string | null,
  period?: Facts["period"],
) {
  const part =
    period && period !== "quarters" && period !== "halves"
      ? (period === "OT" ? " in " : " in the ") +
        periodName[period].replace("-", " ")
      : "";
  const outcome =
    result === "W" ? "a win" : result === "L" ? "a loss" : undefined;
  return (
    part +
    (outcome ? (part ? " of " : " in ") + outcome : "") +
    (opponent ? " against " + opponent : "") +
    " on " +
    date
  );
}

// Keep secondary requested box credits beside the performance. Two
// supported totals can describe the makes and attempts in one reading.
export function supportingCredits(a: Facts, x: Sample) {
  const tail = sampleLine(x, a.measures.slice(1)).filter(
    (m) =>
      m.basis === "total" &&
      !m.derived &&
      !m.outcome &&
      m.raw != null &&
      !m.uncertain,
  );
  const paired = new Set<string>();
  const labels: string[] = [];
  for (const m of tail) {
    if (paired.has(m.key)) continue;
    const kind = /^(fg3?|ft)[ma]$/.exec(m.metric)?.[1];
    const pair =
      kind &&
      tail.filter(
        (other) => other.metric === kind + "m" || other.metric === kind + "a",
      );
    if (kind && pair && volumePhrase(1, pair)) {
      const made = pair.find((f) => f.metric.endsWith("m"))!;
      const taken = pair.find((f) => f.metric.endsWith("a"))!;
      labels.push(
        made.text +
          "/" +
          taken.text +
          " " +
          (kind === "fg3" ? "3P" : kind.toUpperCase()),
      );
      for (const other of pair) paired.add(other.key);
    } else labels.push(m.text + " " + rankedUnit(m));
    if (labels.length === 2) break;
  }
  return labels.join(" · ");
}
