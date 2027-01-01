import { tagged } from "../../api/notes";
import { amount, plural } from "../../lib/resultDisplay";
import { creditNoun } from "../../api/metricTerms";
import { seasonStart } from "../../lib/displayDates";
import type { GameResult } from "../../api/search";
import type { Facts, Sample } from "./answer";
import type { SingleFinding } from "./SingleAnswer";
import { scopeParts } from "./answerScope";
import { clubName, countedSample, thresholdActions } from "./gameScope";
import { cutoffGroup, openingOrder, rankChart } from "./rankIntent";

// These count entities in a sample. Neither the game's metric (often
// points) nor the number of underlying box lines is the requested unit.
const counters = {
  distinct_players: ["players", "Players", "players"],
  distinct_games: ["NBA games", "NBA games", "NBA games"],
  team_games: ["team games", "Team games", "team games"],
  series_wins: ["series_wins", "Series wins", "series wins"],
  series_losses: ["series_losses", "Series losses", "series losses"],
  series_count: ["series_count", "Completed series", "completed series"],
  titles: ["titles", "Championships", "championships"],
  appearances: ["appearances", "Playoff appearances", "playoff appearances"],
  drought: ["seasons", "Longest playoff drought", "consecutive seasons"],
} as const;
export function counter(r: GameResult) {
  const q = r.request,
    key = q.calculation;
  if (
    !Object.hasOwn(counters, key) ||
    q.matchup ||
    q.sequence ||
    q.period ||
    q.analysis ||
    q.split_by_player ||
    (q.basis && q.basis !== "game")
  )
    return;
  const [unit, label, noun] = counters[key as keyof typeof counters];
  if (unit !== r.unit) return;
  const column =
    key === "distinct_games"
      ? "games"
      : key === "team_games"
        ? "team_games"
        : key === "distinct_players"
          ? "players"
          : undefined;
  const postseason = !column;
  if (postseason && (q.subject !== "team" || q.season_type !== "Playoffs"))
    return;
  const ordinary = key === "appearances" && q.steps.length;
  return {
    key,
    column,
    postseason,
    ungrouped: q.group_by === "all",
    sample:
      q.subject === "team"
        ? postseason
          ? "Playoff GP"
          : q.group_by === "all"
            ? "Team games"
            : "GP"
        : q.group_by === "player" ||
            (Array.isArray(q.group_by) && q.group_by.includes("player"))
          ? "GP"
          : "Player games",
    label: ordinary ? "Seasons with matches" : label,
    noun: ordinary ? "seasons with matches" : noun,
  } as const;
}

function counted(a: Facts, grouped = false) {
  const {
    source: r,
    measures: [m],
  } = a;
  if (
    "view" in r ||
    !m ||
    !a.complete ||
    !a.generation ||
    !a.uniqueDrills ||
    r.excluded ||
    r.drill != null ||
    !a.rows.length ||
    a.measures.length !== 1 ||
    m.key !== "primary"
  )
    return;
  const measure = a.gameSamples?.tally;
  if (!measure || measure.key !== m.metric) return;
  const q = r.request,
    by = a.by.join();
  if (grouped ? !measure.column || !by : by && by !== "team" && by !== "player")
    return;
  const years =
    (seasonStart(q.end_season ?? q.season) ?? 0) -
    (seasonStart(q.season) ?? 0) +
    1;
  const ids = new Set<number>();
  for (const x of a.rows) {
    const row = x.row;
    if (!("sample" in row)) return;
    const v = x.values[m.key],
      n = v.raw,
      p = row.sample.performances;
    const id = by === "team" ? row.team_id : row.player_id;
    if (
      (!grouped &&
        by &&
        (!id || ids.has(id) || x.groups[by] !== id || !x.name)) ||
      (grouped &&
        a.by.some(
          (k) =>
            x.groups[k] == null ||
            (k === "team" &&
              row.team_id != null &&
              x.groups.team !== row.team_id) ||
            (k === "player" &&
              row.player_id != null &&
              x.groups.player !== row.player_id),
        )) ||
      Object.keys(x.groups).length !== a.by.length ||
      !x.certain ||
      v.uncertain ||
      !Number.isSafeInteger(n) ||
      n == null ||
      n < 0 ||
      n !== row.value ||
      (row.answer_value != null && n !== row.answer_value) ||
      !Number.isSafeInteger(p) ||
      p < 0 ||
      (measure.column
        ? n !== row.sample[measure.column] || n > p
        : by !== "team" ||
          years < 1 ||
          (n > p && measure.key !== "drought") ||
          (["drought", "titles", "appearances"].includes(measure.key) &&
            n > years))
    )
      return;
    if (id) ids.add(id);
  }
  const unit = (x: Sample) => creditNoun(measure.noun, x.values[m.key].raw!);
  const figure = (x: Sample) => amount(x.values[m.key].raw) + " " + unit(x);
  const scope = scopeParts(a).join(" · ");
  const verbal = countedSample(a);
  const filters =
    verbal &&
    [verbal.noun !== "games" && "in " + verbal.noun, verbal.suffix]
      .filter(Boolean)
      .join(" ");
  const playerLines =
    a.subject === "player" && by !== "player" && measure.column !== "players";
  const qualifier = a.steps.filter((t) => "stat" in t);
  const action =
    a.subject === "player" &&
    by !== "player" &&
    qualifier.length === a.steps.length &&
    qualifier.length &&
    qualifier.every((t) => !t.owner || t.owner === "subject")
      ? thresholdActions(qualifier)
      : undefined;
  const suffix = action
    ? measure.column === "players"
      ? " who " + action + " in a game"
      : " in which a player " + action
    : playerLines && verbal
      ? " in which a player qualified" + (filters ? " " + filters : "")
      : filters
        ? " " + filters
        : "";
  const notes = a.notices.filter(
    (t) => !tagged(r, t, "nonparticipants") || !a.ids.length,
  );
  const volume = (x: Sample) => {
    if (!("sample" in x.row)) return "";
    const s = x.row.sample;
    if (!s.performances && measure.postseason) return "No playoff games";
    if (measure.postseason) return plural(s.performances, "playoff game");
    if (q.subject !== "team")
      return plural(s.performances, by === "player" ? "game" : "player game");
    return s.games ? plural(s.games, "NBA game") : "";
  };
  return {
    measure,
    volume,
    action,
    unit,
    figure,
    scope,
    suffix,
    by,
    m,
    notes,
    playerLines,
  };
}

// The count unit is independent of the grouping. Keep qualifying
// appearances separate from games even where the two happen to agree.
export function groupedTally(a: Facts) {
  if (
    !a.gameSamples?.tally?.column ||
    a.ids.length ||
    a.by.includes("game") ||
    (a.rank && a.by.length === 1 && ["player", "team"].includes(a.by[0]))
  )
    return;
  const plan = counted(a, true);
  if (!plan) return;
  const { measure } = plan;
  const item = a.subject === "player" ? "appearance" : "team game";
  const fixtures = (x: Sample) =>
    "sample" in x.row &&
    measure.column !== "games" &&
    x.row.sample.games != null &&
    x.row.sample.games !== x.games
      ? plural(x.row.sample.games, "game")
      : "";
  return {
    detail: fixtures,
    volume: (x: Sample) =>
      [plural(x.games!, item), fixtures(x)].filter(Boolean).join(" · "),
    distinctPlayers: measure.column === "players",
  };
}

export function countFinding(a: Facts) {
  const [x] = a.rows;
  if (
    !a.whole ||
    a.rank ||
    a.rows.length !== 1 ||
    (!a.ids.length && a.by.length)
  )
    return;
  const result = counted(a);
  if (!result) return;
  const {
    measure,
    volume,
    action,
    unit,
    figure,
    scope,
    suffix,
    by,
    m,
    notes,
    playerLines,
  } = result;
  const subject =
    by === "team" ? clubName(x.name).replace(/^the /, "The ") : x.name;
  const title = by
    ? undefined
    : measure.column === "players"
      ? "Players who qualified"
      : measure.label;
  const actionVerb =
    measure.key === "drought"
      ? " went without a playoff appearance for "
      : measure.key === "titles"
        ? " won "
        : " had ";
  const context = [volume(x), scope].filter(Boolean).join(" · ");
  const lead = by ? subject + actionVerb : "";
  const end =
    action && !by && measure.column === "players"
      ? " " + action + " in at least one game."
      : !by
        ? (playerLines ? "" : " qualified") + suffix + "."
        : suffix + ".";
  const line: SingleFinding = {
    x,
    title,
    heading: by ? measure.label : undefined,
    readings: [{ value: amount(x.values[m.key].raw), unit: unit(x) }],
    basis: volume(x),
    lead,
    figure: figure(x),
    end,
    conditions: scope,
    notices: notes,
    context: "",
  };
  const standalone = [by && x.name, measure.label, context]
    .filter(Boolean)
    .join(" · ");
  return { line, standalone, caption: standalone, story: undefined };
}

export function countRanking(a: Facts) {
  const rank = a.rankingBy;
  if (!rank || a.purpose !== "ranking" || a.ids.length || !a.by.length) return;
  const result = counted(a);
  if (!result) return;
  const proof = openingOrder(a);
  if (!proof) return;
  const { measure, volume, unit, figure, scope, suffix, by, m } = result;
  const { sorted, tied, leaders } = proof,
    [first] = leaders;
  const who =
    by === "team" ? clubName(first.name).replace(/^the /, "The ") : first.name;
  const high = rank.order === "desc";
  const drought = measure.key === "drought";
  // Zero playoff appearances cannot affect a positive series leader.
  // Keep the scope note for droughts, low totals and zero ties.
  const notes =
    high && measure.postseason && !drought && first.values[m.key].raw! > 0
      ? result.notes.filter((t) => !tagged(a.source, t, "nonparticipants"))
      : result.notes;
  const heading = drought
    ? (high ? "Longest" : "Shortest") + " playoff drought"
    : (high ? "Most " : "Fewest ") + measure.noun;
  const tag = (tied > 1 ? tied + " tied for first" : "#1") + " · " + heading;
  const entries = leaders.slice(0, 3).map((x) => ({
    x,
    value: amount(x.values[m.key].raw),
    unit: unit(x),
    basis: volume(x),
  }));

  const context = [scope, cutoffGroup(a, sorted, by) || rank.limit]
    .filter(Boolean)
    .join(" · ");
  const story =
    tied !== 1
      ? undefined
      : drought
        ? who + " went " + figure(first) + " without reaching the playoffs."
        : who +
          (measure.key === "titles" ? " won the " : " had the ") +
          heading.replace(/^./, (c) => c.toLowerCase()) +
          suffix +
          ".";
  const second = tied === 1 && sorted[1]?.row.tied === 1 && sorted[1];
  const standalone = [heading, context, ...notes].filter(Boolean).join(" · ");
  return {
    heading,
    entries,
    tag,
    tied,
    unit: m.label,
    story,
    standalone,
    caption: standalone,
    volume,
    context,
    classicContext: context,
    notices: notes,
    game: false,
    partial: undefined,
    entry: undefined,
    date: undefined,
    credits: "",
    condition: undefined,
    conditionInStory: false,
    warning: undefined,
    runner: second ? second.name + " · " + figure(second) : undefined,
    chart: rankChart(sorted, m.key, (x) => x.name, true),
  };
}
