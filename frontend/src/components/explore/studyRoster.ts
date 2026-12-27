import { metricLabels, type Metric } from "../../api/search";
import type { GameStage, Stage, StudyResult, StudyRow } from "../../api/study";
import { playerCount } from "../../lib/playerCount";
import { amount, basketballNumber, plural } from "../../lib/resultDisplay";
import { format } from "../../lib/studyDisplay";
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
export function playerSource(r: StudyResult, count: number) {
  const [s] = r.request.stages;
  const population = r.stages.find((x) => x.name === s.name);
  if (
    count > 0 &&
    complete(r) &&
    population?.keys.join() === "player" &&
    population.groups === count &&
    r.drill == null &&
    !r.support
  )
    return { name: s.name, label: "View " + plural(count, "player") };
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
  return m.op === "distinct" && m.column === "player" && !m.weight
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
    s.by?.join() === "player" &&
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

// A count answers "how many", never "who led". Use the engine's full
// group count, not the current page or a selected row's rank.
export function qualifyingPlayers(r: StudyResult): StudyStory | undefined {
  const [s, summary] = r.request.stages;
  if (s.kind !== "games" || r.request.stages.length > 2 || !complete(r)) return;
  const rule = doubleFigures(s),
    ordinary = playerCount(r.request);
  if (!rule && (!ordinary || ordinary.monthly)) return;
  const key = directCount(summary, s);
  if (summary && !key) return;
  const groups = r.stages.find((t) => t.name === s.name);
  if (
    groups?.keys.join() !== "player" ||
    groups.groups < 0 ||
    !Number.isSafeInteger(groups.groups)
  )
    return;
  const n = groups.groups;
  const counted = !!key && summary.name === r.view;
  const [row] = r.rows;
  const header = rule ? "Averaging a " + rule.name : "Qualifying players";
  const noun = rule?.noun ?? "games";
  const conditions =
    rule &&
    (rule.minimum > 1
      ? "Minimum " + sampleCount(rule.minimum, noun)
      : noun === "games"
        ? "No minimum"
        : rule.label + " · No minimum");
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
        conditions: ordinary.threshold,
      };
    }
  }
  const action = rule
    ? " averaged a " + rule.name + " or better"
    : (ordinary!.averaged ? " averaged " : " had ") + ordinary!.threshold;
  return {
    heading: "",
    value: amount(n),
    unit: n === 1 ? "player" : "players",
    tableTitle: header,
    conditions,
    detail,
    sentence: plural(n, "player") + action + ".",
    sourceView: counted ? playerSource(r, n) : undefined,
  };
}
