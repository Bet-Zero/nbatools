import type { GameStage, StudyResult, StudyRow } from "../../api/study";
import { amount, plural } from "../../lib/resultDisplay";
import { describeStep } from "../../lib/search";
import { aggregateThreshold, floorLabels } from "../../lib/statLines";
import { modes } from "../../lib/studies";
import { metricLabels, type Metric } from "../../api/search";
import { clubName, sampleParts } from "./gameScope";
import { windowScope } from "./studyWindow";
import { frequencyStory } from "./studyFrequency";
import { confirmedFirst } from "./groupFinding";
import { labels } from "./split";
import { studyLabel, studyMeasures, studyValue } from "./studyCard";
import type { StudyStory } from "./studyStory";

export function ratingOpponents(r: StudyResult, s: GameStage) {
  const link = s.member;
  const team = r.request.stages.find((x) => x.name === link?.stage);
  if (
    !link ||
    link.on.opponent !== "team" ||
    link.on.season !== "season" ||
    Object.keys(link.on).length !== 2 ||
    team?.kind !== "ratings" ||
    team.season !== s.season ||
    team.end_season !== s.end_season ||
    team.season_type !== s.season_type ||
    team.having?.length ||
    team.player_ids?.length
  )
    return;
  const rank = team.rank;
  if (
    !rank?.top ||
    rank.within?.join() !== "season" ||
    rank.focus_id ||
    !["def_rating", "off_rating"].includes(rank.column)
  )
    return;
  const defense = rank.column === "def_rating";
  const top = rank.order === (defense ? "asc" : "desc");
  const basis =
    (defense ? "points allowed" : "points scored") + " per 100 possessions";
  return {
    label:
      (top ? "top " : "bottom ") +
      rank.top +
      (defense ? " defenses" : " offenses"),
    criterion: (rank.order === "asc" ? "fewest" : "most") + " " + basis,
    definition:
      "Final " +
      basis +
      ", " +
      (rank.order === "asc" ? "lowest" : "highest") +
      " first. Cutoff ties included.",
  };
}

const day = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
function dates({ first_date: a, last_date: b }: StudyRow["values"]) {
  if (typeof a !== "string" || typeof b !== "string") return;
  const start = Date.parse(a),
    end = Date.parse(b);
  if (start <= end) return day.formatRange(start, end);
}

// A step before a window changes which games fill it. A step after it only
// filters those games. Keep this order even for a single remaining game.
function selection(s: GameStage, pool?: string) {
  const before = s.steps ?? [],
    w = s.window;
  const steps = before.map((x) => describeStep(x));
  if (pool) steps.push("Against " + pool);
  if (w) {
    if (
      !w.size ||
      !["first", "last"].includes(w.mode) ||
      w.max_gap != null ||
      w.min_age != null ||
      w.max_age != null
    )
      return;
    let unit =
      w.clock === "calendar"
        ? "day"
        : w.clock === "team"
          ? "team game"
          : "game";
    const location =
      before.length > 0 && before.every((t) => "wl" in t || "venue" in t)
        ? sampleParts(before, {})
        : undefined;
    if (!pool && unit === "game" && location) {
      steps.length = 0;
      unit = location.noun
        .replace(/losses$/, "loss")
        .replace(/(win|game)s$/, "$1");
    }
    const count =
      unit.endsWith("loss") && w.size > 1
        ? amount(w.size) + " " + unit + "es"
        : plural(w.size, unit);
    steps.push(
      modes[w.mode] + " " + count + (w.reset === "career" ? " of career" : ""),
    );
    for (const x of w.after ?? []) steps.push(describeStep(x));
  }
  return steps.join(" → ");
}

export function restricted(s: GameStage) {
  return (
    s.rank ||
    s.having?.length ||
    s.end_season ||
    s.period ||
    s.shots ||
    s.opposed ||
    s.game_ids?.length ||
    s.opponent_ids?.length ||
    s.start_date ||
    s.end_date ||
    s.boundary ||
    s.bands?.length ||
    s.subtotals?.length ||
    s.grid ||
    (s.basis && s.basis !== "game")
  );
}

// Ranking players or teams changes the question, not the order of the
// clock and its filters. Keep the qualifying measures in the table.
export function windowLeader(
  r: StudyResult,
  s: GameStage,
): StudyStory | undefined {
  const { rank, window: w, having = [], minimums = [] } = s;
  const subject = s.subject ?? "player";
  if (
    !rank ||
    !w ||
    rank.focus_id ||
    rank.within?.length ||
    rank.percentile ||
    rank.weight ||
    r.request.stages.length !== 1 ||
    r.offset ||
    !r.membership_complete ||
    !r.rank_complete ||
    r.additional_possible_groups ||
    s.member ||
    s.compute?.length ||
    s.player_ids?.length ||
    s.team_ids?.length ||
    s.by?.join() !== subject ||
    restricted({ ...s, rank: undefined, having: [] }) ||
    minimums.some((m) => m.by.join() !== subject || !floorLabels[m.stat])
  )
    return;
  const order = selection(s);
  const key = rank.column;
  const column = r.columns[key];
  const tests = having.map(aggregateThreshold);
  if (
    !order ||
    !column ||
    !/^(avg|total)_/.test(key) ||
    tests.some((t) => !t) ||
    s.measures.some((m) => m !== key && !having.some((t) => t.column === m))
  )
    return;
  const first = (r.leaders ?? r.rows).filter((x) => x.rank === 1);
  const [row] = first;
  if (
    first.length !== 1 ||
    row.tied !== 1 ||
    !confirmedFirst(row.evidence) ||
    row.evidence.verified_tied !== 1 ||
    row.evidence.uncertain_measures.length ||
    row.missing.length ||
    !row.labels[subject] ||
    !Number.isFinite(row.values[key])
  )
    return;
  const { games, slots } = row.values;
  const period = dates(row.values);
  if (
    !period ||
    typeof games !== "number" ||
    games <= 0 ||
    typeof slots !== "number"
  )
    return;
  const unit = key.startsWith("avg_")
    ? (labels[key.slice(4)] ?? column.unit)
    : column.unit;
  const whom = String(row.labels[subject]);
  const name =
    subject === "team" ? clubName(whom).replace(/^the /, "The ") : whom;
  const label =
    metricLabels[key.replace(/^(avg|total)_/, "") as Metric]?.toLowerCase();
  const figure =
    studyValue(r, row, key) +
    " " +
    (label ? label + (key.startsWith("avg_") ? " per game" : "") : unit);
  const scope = windowScope({ stage: s, games, slots });
  const finding =
    rank.order === "desc"
      ? name + " led with " + figure
      : name + " ranked lowest with " + figure;
  const single = r.notes.includes("Some results use a single game.");
  return {
    identity: row,
    heading:
      (rank.order === "asc" ? "Lowest " : "Highest ") + unit + " · " + order,
    value: studyValue(r, row, key),
    unit,
    sample: [plural(games, "game"), period].join(" · "),
    conditions: [
      ...minimums.map((m) => amount(m.minimum) + "+ " + floorLabels[m.stat]),
      ...tests,
      rank.top
        ? "Through rank " + rank.top + " including ties"
        : plural(r.group_count, "qualifying " + subject),
      slots !== w.size && amount(slots) + " of " + w.size + " available",
      single
        ? "Single-game samples included"
        : r.notes.some((n) => n.startsWith("Windows shorter than ")) &&
          "Shorter samples included",
    ]
      .filter(Boolean)
      .join(" · "),
    sentence:
      finding + " in " + (scope ?? plural(games, "qualifying game")) + ".",
    coverage: r.complete
      ? undefined
      : "Partial coverage · First place confirmed · Other results may change",
    tableTitle: unit + " rankings",
  };
}

// A team share uses the entire club sample. Do not imply that the
// denominator is limited to games the player appeared in.
function contribution(r: StudyResult, row: StudyRow): StudyStory | undefined {
  const [player, team, match] = r.request.stages;
  if (
    r.request.stages.length !== 3 ||
    match?.kind !== "match" ||
    match.mode !== "benchmark" ||
    match.rank ||
    match.having?.length ||
    match.compute?.length !== 1 ||
    match.on.join() !== "team" ||
    player.kind !== "games" ||
    team.kind !== "games" ||
    player.name !== match.left ||
    team.name !== match.right ||
    player.subject === "team" ||
    team.subject !== "team" ||
    team.player_ids?.length ||
    player.player_ids?.length !== 1 ||
    player.player_ids[0] !== row.keys.player ||
    player.season !== team.season ||
    player.season_type !== team.season_type ||
    !row.labels.player ||
    !row.labels.team ||
    [player, team].some(
      (s) =>
        restricted(s) ||
        s.member ||
        s.window ||
        s.steps?.length ||
        s.minimums?.length ||
        s.compute?.length ||
        s.team_ids?.length !== 1 ||
        s.team_ids[0] !== row.keys.team ||
        s.measures.length !== 1,
    )
  )
    return;
  const [formula] = match.compute,
    [key] = player.measures;
  const a = player.name + "." + key,
    b = team.name + "." + key;
  if (
    formula.op !== "share" ||
    !key.startsWith("total_") ||
    team.measures[0] !== key ||
    formula.args?.join() !== [a, b].join() ||
    !r.columns[formula.id] ||
    !r.columns[b] ||
    typeof row.values[formula.id] !== "number" ||
    typeof row.values[a] !== "number" ||
    typeof row.values[b] !== "number" ||
    row.values[b] <= 0
  )
    return;
  return {
    identity: row,
    displayName: String(row.labels.player),
    heading:
      "Share of " +
      row.labels.team +
      " " +
      r.columns[b].label.replace(/^Total /i, "").toLowerCase(),
    value: studyValue(r, row, formula.id),
    unit: "",
    sample:
      amount(row.values[a]) +
      " of " +
      amount(row.values[b]) +
      " " +
      r.columns[b].unit,
    sentence: "The team total includes games the player missed.",
    tableTitle: "Player and team totals",
  };
}

/** The selection mechanism is part of the scope, not the requested measure.
 * Use only when the identity, basis and all restrictions can be named. */
export function sampleStory(
  r: StudyResult,
  row: StudyRow,
): StudyStory | undefined {
  if (
    r.additional_possible_groups ||
    r.stages.some(
      (s) => !s.complete || !s.membership_complete || s.rank_complete === false,
    )
  )
    return;
  const s = r.request.stages.at(-1)!;
  if (s.kind === "match") return contribution(r, row);
  if (s.kind === "summary") {
    const [source] = r.request.stages;
    if (
      r.request.stages.length === 2 &&
      source.kind === "games" &&
      !restricted({ ...source, opponent_ids: undefined })
    )
      return frequencyStory(r, source, s);
    return;
  }
  const games = row.values.games;
  if (
    s.kind !== "games" ||
    restricted(s) ||
    typeof games !== "number" ||
    games <= 0
  )
    return;
  const subject = s.subject ?? "player";
  const ids = subject === "team" ? s.team_ids : s.player_ids;
  if (
    s.by?.join() !== subject ||
    ids?.length !== 1 ||
    ids[0] !== row.keys[subject] ||
    !row.labels[subject] ||
    (subject === "team" ? s.player_ids : s.team_ids)?.length ||
    s.minimums?.some((m) => m.by.join() !== subject || !floorLabels[m.stat])
  )
    return;
  const pool = ratingOpponents(r, s);
  if ((s.member && !pool) || r.request.stages.length !== (pool ? 2 : 1)) return;
  const order = selection(s, pool?.label);
  if (order === undefined) return;
  const { keys, main } = studyMeasures(r);
  if (
    !keys.length ||
    keys.some((k) => typeof row.values[k] !== "number") ||
    (s.compute?.length &&
      (!main ||
        !["product", "per_minute", "ratio"].includes(main.op) ||
        keys.length !== 1 ||
        studyLabel(r, main.id) !== r.columns[main.id].unit))
  )
    return;
  const record =
    keys.length === 3 &&
    ["wins", "losses", "win_pct"].every((k) => keys.includes(k));
  const line = record
    ? [
        {
          value:
            amount(Number(row.values.wins)) +
            "–" +
            amount(Number(row.values.losses)),
          unit: "W–L",
        },
      ]
    : keys.map((k) => ({
        value: studyValue(r, row, k),
        unit: k.startsWith("avg_")
          ? (labels[k.slice(4)] ?? r.columns[k].unit)
          : k.startsWith("total_")
            ? r.columns[k].unit
            : studyLabel(r, k),
      }));
  const [key] = keys;
  const [made, attempted] = row.rate_inputs?.[key] ?? [];
  const attempts =
    /^(fg|fg3|ft)_pct$/.test(key) && made != null && attempted != null
      ? amount(made) + " of " + amount(attempted) + " attempts"
      : undefined;
  const w = s.window;
  const short =
    w && typeof row.values.slots === "number" && row.values.slots !== w.size;
  const fullWindow =
    w?.size === games &&
    (!w.clock || w.clock === "appearance") &&
    !short &&
    !w.after?.length;
  const sample = [
    !fullWindow && plural(games, "game"),
    attempts,
    dates(row.values),
  ]
    .filter(Boolean)
    .join(" · ");
  const conditions = [
    short &&
      (row.context.window_size ?? row.values.slots + " of " + w.size) +
        " available",
    ...(s.minimums?.map(
      (m) => "Minimum " + amount(m.minimum) + " " + floorLabels[m.stat],
    ) ?? []),
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    identity: row,
    gameSample: {
      stage: s,
      games,
      attempts,
      dates: dates(row.values),
      pool: pool?.label,
      slots:
        typeof row.values.slots === "number" ? row.values.slots : undefined,
    },
    heading: order,
    ...line[0],
    line: line.length > 1 ? line : undefined,
    sample,
    conditions,
    sentence: pool?.definition ?? "",
    detail: record
      ? studyValue(r, row, "win_pct") + " win rate"
      : main
        ? s.measures
            .map((k) => studyValue(r, row, k) + " " + r.columns[k].unit)
            .join(" · ")
        : undefined,
    tableTitle: main ? "Calculation" : record ? "Record" : "Game sample",
  };
}
