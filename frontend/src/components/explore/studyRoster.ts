import { notice } from "../../api/notes";
import { warningNotes } from "./answerNotes";
import { metricLabels, type Metric } from "../../api/search";
import type { GameStage, Stage, StudyResult, StudyRow } from "../../api/study";
import { distinctCount, certifiedMembers } from "../../lib/distinctCount";
import { amount, basketballNumber, plural } from "../../lib/resultDisplay";
import { format } from "../../lib/studyDisplay";
import { ratings } from "../../lib/studies";
import { playerScope, verifiedSubject } from "./studyPair";
import { sampleCount } from "./split";
import type { StudyStory } from "./studyStory";

const figures: Record<string, string> = {
  avg_pts: "PPG",
  avg_reb: "RPG",
  avg_ast: "APG",
  avg_stl: "SPG",
  avg_blk: "BPG",
};

// Recognize the basketball definition only for the exact five season
// averages and thresholds. A count of tests can mean many other things.
export function doubleFigures(s: Stage) {
  const f = s.compute?.[0],
    cut = s.having?.[0],
    rank = s.rank;
  if (
    s.kind !== "games" ||
    s.opposed ||
    s.player_ids?.length ||
    !f ||
    s.compute?.length !== 1 ||
    f.op !== "count_if" ||
    f.tests?.length !== 5 ||
    s.measures.length !== 5 ||
    !Object.keys(figures).every(
      (k) =>
        s.measures.includes(k) &&
        f.tests!.some((t) => t.column === k && t.op === "ge" && t.value === 10),
    ) ||
    !cut ||
    s.having?.length !== 1 ||
    cut.column !== f.id ||
    cut.op !== "ge" ||
    (cut.value !== 2 && cut.value !== 3) ||
    !rank ||
    rank.column !== f.id ||
    rank.order !== "desc" ||
    rank.top ||
    rank.within?.length ||
    rank.focus_id ||
    rank.percentile ||
    rank.weight
  )
    return;
  const scope = playerScope(s);
  if (!scope) return;
  return {
    ...scope,
    key: f.id,
    needed: cut.value,
    name: cut.value === 3 ? "triple-double" : "double-double",
  };
}
function complete(r: StudyResult) {
  return (
    r.complete &&
    r.membership_complete &&
    r.rank_complete !== false &&
    !r.possible_entrants?.length &&
    !r.withheld?.length &&
    !r.additional_possible_groups &&
    r.stages.every(
      (t) =>
        t.complete &&
        t.membership_complete &&
        t.rank_complete !== false &&
        !t.additional_possible_groups,
    )
  );
}

// A mean of season ratings gives each team one vote, even when their games
// or possession counts differ. Keep the source table linked to that mean.
export function teamRatings(r: StudyResult): StudyStory | undefined {
  const [s, summary] = r.request.stages;
  if (
    r.request.stages.length !== 2 ||
    s.kind !== "ratings" ||
    s.end_season ||
    s.player_ids?.length ||
    s.measures.length !== 1 ||
    summary?.kind !== "summary" ||
    summary.source !== s.name ||
    summary.by.join() !== "season" ||
    summary.metrics.length !== 1 ||
    r.request.stages.some(
      (x) => x.having?.length || x.compute?.length || x.rank,
    ) ||
    !complete(r)
  )
    return;
  const [key] = s.measures,
    [metric] = summary.metrics;
  const source = r.stages.find((t) => t.name === s.name);
  const n = source?.groups;
  if (
    !Object.hasOwn(ratings, key) ||
    metric.op !== "mean" ||
    metric.weight !== "equal" ||
    metric.column !== key ||
    source?.keys?.join() !== "season,team" ||
    !n ||
    !Number.isSafeInteger(n) ||
    n < 1
  )
    return;
  const league = r.view === summary.name;
  const k = league ? metric.id : key;
  const col = r.columns[k];
  const pace = key === "pace";
  if (
    !col ||
    col.dimension !== key ||
    col.unit !== (pace ? "possessions/48" : "PTS/100") ||
    (league && col.denominator !== "equal") ||
    (!league && r.view !== s.name) ||
    r.group_count !== (league ? 1 : n) ||
    !r.rows.length ||
    r.rows.some(
      (row) =>
        row.keys.season !== s.season ||
        (league
          ? Object.keys(row.keys).length !== 1
          : typeof row.keys.team !== "number" || !row.labels.team) ||
        !row.evidence.eligibility_complete ||
        !row.evidence.membership_complete ||
        row.evidence.uncertain_measures.length ||
        row.missing.length ||
        !Number.isFinite(row.values[k]),
    )
  )
    return;
  const label = ratings[key];
  const basis = pace
    ? "possessions per 48 minutes"
    : "points per 100 possessions";
  const tableTitle = league ? "League average" : label + " by team";
  const count = plural(n, "team");
  if (!league && r.drill == null)
    return {
      heading: "NBA · " + count,
      unit: label,
      tableTitle,
      sentence:
        label +
        " measures " +
        (key === "def_rating"
          ? "points allowed per 100 possessions"
          : key === "net_rating"
            ? "scoring margin per 100 possessions"
            : basis) +
        ".",
      conditions: "Each team counts equally toward the NBA average.",
    };
  if (r.rows.length !== 1) return;
  const [row] = r.rows;
  const games = row.context.games_played;
  if (
    !league &&
    (typeof games !== "number" || !Number.isSafeInteger(games) || games < 1)
  )
    return;
  const value = format(row.values[k], col.unit, col.precision).replace(
    /^-/,
    "−",
  );
  const team = league ? "NBA teams" : String(row.labels.team);
  const action =
    key === "def_rating"
      ? " allowed "
      : key === "off_rating"
        ? " scored "
        : " averaged ";
  const figure = value + " " + basis;
  return {
    teamCount: league ? n : undefined,
    heading: league ? "NBA · Average " + label.toLowerCase() : label,
    ...(!league && {
      identity: row,
      displayName: team,
      sample: plural(Number(games), "game"),
    }),
    value,
    unit: "",
    sentence:
      (key === "net_rating"
        ? league
          ? "The average net rating was "
          : team + " had a net rating of "
        : team + action + (league && !pace ? "an average of " : "")) +
      figure +
      ".",
    conditions: league ? "All " + count + " count equally." : undefined,
    tableTitle,
    sourceView:
      league && !r.support && r.drill == null
        ? { name: s.name, label: "View " + count }
        : undefined,
  };
}

// Only compact a shared season and cutoff. The table keeps the full
// context when even one record is from a different date or incomplete.
export function seasonRecords(r: StudyResult) {
  const s = r.request.stages.find((t) => t.name === r.view);
  return (
    s?.kind === "ratings" &&
    !s.player_ids?.length &&
    !s.end_season &&
    r.stages.find((t) => t.name === s.name)?.keys?.join() === "season,team" &&
    complete(r) &&
    !!r.rows.length &&
    r.rows.every(
      ({ keys, labels, context: c }) =>
        keys.season === s.season &&
        typeof keys.team === "number" &&
        !!labels.team &&
        c.as_of_date === r.cutoff &&
        [c.wins, c.losses].every(
          (v) => typeof v === "number" && Number.isSafeInteger(v) && v >= 0,
        ) &&
        c.games_played === Number(c.wins) + Number(c.losses),
    )
  );
}

export function memberSource(
  r: StudyResult,
  count: number,
  subject: "team" | "player" = "player",
) {
  const [s] = r.request.stages;
  const population = r.stages.find((x) => x.name === s.name);
  if (
    count > 0 &&
    certifiedMembers(r) &&
    population?.keys?.join() === subject &&
    population.groups === count &&
    r.drill == null &&
    !r.support
  )
    return { name: s.name, label: "View " + plural(count, subject) };
}

function directCount(s: Stage | undefined, source: GameStage) {
  if (
    s?.kind !== "summary" ||
    s.source !== source.name ||
    s.by.length ||
    s.rank ||
    s.having?.length ||
    s.compute?.length ||
    s.metrics.length !== 1
  )
    return;
  const m = s.metrics[0];
  return m.op === "distinct" &&
    m.column === (source.subject ?? "player") &&
    !m.weight
    ? m.id
    : undefined;
}

type CategoryRule = ReturnType<typeof doubleFigures>;

export function countSeason(r: StudyResult) {
  const [s, t] = r.request.stages;
  if (
    r.request.stages.length === 2 &&
    s.kind === "games" &&
    r.view === t.name &&
    s.by?.join() === (s.subject ?? "player") &&
    directCount(t, s) &&
    !r.rows.some((row) => Object.keys(row.keys).length)
  ) {
    return (
      [s.season, s.end_season]
        .filter(Boolean)
        .join(" through ")
        .replaceAll("-", "–") +
      " " +
      s.season_type
    );
  }
}

// Do not round, for instance, 9.99 up to a qualifying ten on a stat line.
export function nearTen(r: StudyResult, k: string, value: number) {
  if (value < 9.95 || value >= 10 || !Object.hasOwn(figures, k)) return;
  const s = r.request.stages.find((s) => s.name === r.view);
  if (!s || !doubleFigures(s)) return;
  for (const digits of [2, 3]) {
    const label = value.toFixed(digits);
    if (Number(label) < 10) return label;
  }
  return "<10";
}

function qualifiedLine(
  row: StudyRow,
  s: GameStage,
  r: StudyResult,
  rule: CategoryRule,
) {
  const gp = row.values.games;
  if (
    !verifiedSubject(row) ||
    typeof gp !== "number" ||
    !Number.isSafeInteger(gp) ||
    gp < (rule?.minimum ?? 1) ||
    !s.measures.every(
      (k) =>
        typeof row.values[k] === "number" &&
        Number.isFinite(row.values[k]) &&
        r.columns[k],
    )
  )
    return;
  if (!rule) return { gp };
  const selected = Object.keys(figures).filter(
    (k) => Number(row.values[k]) >= 10,
  );
  if (
    !row.evidence.position_complete ||
    !row.evidence.ties_complete ||
    selected.length !== row.values[rule.key] ||
    selected.length < rule.needed
  )
    return;
  return { gp, selected };
}

// Call only for a certified qualifying list. The original warning stays
// in the explanation, and on the card if the two counts do not agree.
function rosterNotices(r: StudyResult) {
  const stage = r.stages[0],
    n = stage?.excluded?.unresolved;
  if (
    r.stages.length !== 1 ||
    r.drill != null ||
    r.support ||
    stage?.name !== r.view ||
    !r.membership_complete ||
    !r.complete ||
    r.rank_complete !== true ||
    !stage.membership_complete ||
    !stage.complete ||
    stage.rank_complete !== true ||
    stage.groups !== r.group_count ||
    !r.rows.every(
      ({ evidence: e }) =>
        e.eligibility_complete &&
        e.membership_complete &&
        !e.uncertain_measures.length,
    ) ||
    !n ||
    n < 1 ||
    !Number.isSafeInteger(n)
  )
    return;
  const matches = (x: { count?: number }) => x.count === n;
  const note = notice(r, "excluded_support", matches);
  if (!note || !notice(stage, "excluded_support", matches)) return;
  return warningNotes(r).map((text) =>
    text === note
      ? plural(n, "unresolved player-game record") +
        (n === 1 ? " was" : " were") +
        " excluded. " +
        (n === 1 ? "It" : "They") +
        " cannot change who qualified."
      : text,
  );
}

// A count answers "how many", never "who led". Use the engine's full
// group count, not the current page or a selected row's rank.
export function qualifyingPlayers(r: StudyResult): StudyStory | undefined {
  const [s, summary] = r.request.stages;
  const ordinary = distinctCount(r.request);
  if (
    ordinary &&
    !ordinary.monthly &&
    s.kind === "games" &&
    r.view === s.name &&
    !r.support &&
    r.drill == null &&
    (ordinary.subject === "team" || ordinary.rowCount || !r.complete)
  ) {
    const { subject, action, threshold } = ordinary;
    const source = r.stages.find((t) => t.name === s.name);
    const n = r.group_count;
    if (
      !certifiedMembers(r) ||
      source?.keys?.join() !== subject ||
      source.groups !== n ||
      !Number.isSafeInteger(n) ||
      n < r.rows.length ||
      !r.rows.length ||
      new Set(r.rows.map((x) => x.keys[subject])).size !== r.rows.length ||
      !r.rows.every(
        (x) =>
          typeof x.keys[subject] === "number" &&
          x.labels[subject] &&
          x.evidence.membership_complete &&
          x.evidence.eligibility_complete,
      )
    )
      return;
    return {
      heading: "",
      value: amount(n),
      unit: n === 1 ? subject : subject + "s",
      sentence: plural(n, subject) + action + threshold + ".",
      tableTitle: ordinary.who + " who qualified",
      conditions: ordinary.minimum,
      coverage: !r.complete
        ? "Membership is confirmed. Individual figures can change."
        : undefined,
    };
  }
  if (
    s.kind !== "games" ||
    r.request.stages.length > 2 ||
    !complete(r) ||
    s.subject === "team"
  )
    return;
  const rule = doubleFigures(s);
  if (!rule && (!ordinary || ordinary.monthly)) return;
  const key = directCount(summary, s);
  if (summary && !key) return;
  const groups = r.stages.find((t) => t.name === s.name);
  if (
    groups?.keys?.join() !== "player" ||
    groups.groups < 0 ||
    !Number.isSafeInteger(groups.groups)
  )
    return;
  const n = groups.groups;
  const counted = !!key && summary.name === r.view;
  const [row] = r.rows;
  const header = rule ? "Averaging a " + rule.name : "Qualifying players";
  const noun = rule?.noun ?? "games";
  const conditions = rule
    ? rule.minimum > 1
      ? "Minimum " + sampleCount(rule.minimum, noun)
      : noun === "games"
        ? "No minimum"
        : rule.label + " · No minimum"
    : ordinary?.minimum;
  const detail =
    rule &&
    "Double figures per game in at least " +
      (rule.needed === 2 ? "two" : "three") +
      " of points, rebounds, assists, steals and blocks.";
  if (counted) {
    if (
      !rule ||
      r.group_count !== 1 ||
      r.rows.length !== 1 ||
      row.values[key] !== n ||
      !row.evidence.eligibility_complete ||
      !row.evidence.membership_complete ||
      row.missing.length ||
      row.evidence.uncertain_measures.length
    )
      return;
  } else {
    if (
      s.name !== r.view ||
      n !== r.group_count ||
      !n ||
      !row ||
      !r.rows.every((x) => qualifiedLine(x, s, r, rule))
    )
      return;
    if (n === 1 || r.drill != null) {
      const who = row.labels.player;
      const { gp, selected } = qualifiedLine(row, s, r, rule)!;
      if (
        r.rows.length !== 1 ||
        (r.drill != null &&
          (r.drill < 0 ||
            r.drill >= n ||
            !r.support ||
            r.support.scope ||
            r.support.count !== gp))
      )
        return;
      const common = {
        identity: row,
        unit: "",
        conditions,
        detail,
        tableTitle: header,
        notices: rule ? rosterNotices(r) : undefined,
        sample: sampleCount(gp, noun),
        gameSample: { stage: s, games: gp, qualifier: true },
      };
      if (selected) {
        if (selected.length > 3) return;
        const achievement =
          selected.length === 3 ? "triple-double" : "double-double";
        return {
          ...common,
          heading: n === 1 ? "" : "One of " + plural(n, "qualifier"),
          line: selected.map((k) => ({
            unit: figures[k],
            value: basketballNumber(Number(row.values[k])),
          })),
          sentence:
            who +
            (n === 1 ? " was the only player to average a " : " averaged a ") +
            achievement +
            ".",
        };
      }
      if (!ordinary || s.end_season) return;
      const line = s.measures.map((k) => ({
        unit: figures[k] ?? r.columns[k].unit,
        value: format(row.values[k], r.columns[k].unit, r.columns[k].precision),
      }));
      const key = s.measures[0];
      const stat = metricLabels[key.slice(6) as Metric];
      const sentence =
        line.length === 1 && key.startsWith("total_") && stat
          ? who +
            " totaled " +
            line[0].value +
            " " +
            stat.toLowerCase() +
            " in " +
            plural(gp, "game") +
            "."
          : who + " qualified across " + plural(gp, "game") + ".";
      return {
        ...common,
        heading: "Qualified",
        line,
        sentence,
        sample: undefined,
        conditions: [ordinary.threshold, ordinary.minimum]
          .filter(Boolean)
          .join(" · "),
      };
    }
  }
  const action = rule
    ? " averaged a " + rule.name + " or better"
    : ordinary!.action + ordinary!.threshold;
  return {
    heading: "",
    value: amount(n),
    unit: n === 1 ? "player" : "players",
    tableTitle: header,
    notices: rule ? rosterNotices(r) : undefined,
    conditions,
    detail,
    sentence: plural(n, "player") + action + ".",
    sourceView: counted ? memberSource(r, n) : undefined,
  };
}
