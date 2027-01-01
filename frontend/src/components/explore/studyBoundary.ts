import { playerName } from "../../lib/search";
import { tagged } from "../../api/notes";
import type { Facts } from "./answer";
import type {
  Boundary,
  GameStage,
  StudyResult,
  StudyRow,
  Support,
} from "../../api/study";
import { shortDate } from "./gameScope";
import { contributingStages } from "../../lib/studies";
import { amount, plural } from "../../lib/resultDisplay";
import type { StudyStory } from "./studyStory";

function onSide(value: unknown, end: string, op: Boundary["op"]) {
  if (typeof value !== "string" || !/^\d{4}-\d\d-\d\d$/.test(value))
    return false;
  return op === "lt"
    ? value < end
    : op === "le"
      ? value <= end
      : op === "gt"
        ? value > end
        : value >= end;
}

function firstRunningWindow(run: GameStage, id: number) {
  const { rank, window } = run;
  return (
    window?.mode === "running" &&
    !window.size &&
    (!window.clock || window.clock === "appearance") &&
    run.player_ids?.length === 1 &&
    run.player_ids[0] === id &&
    run.by?.join() === "player" &&
    rank?.column === "last_date" &&
    rank.order === "asc" &&
    rank.within?.join() === "player" &&
    rank.top === 1 &&
    !rank.focus_id &&
    !rank.weight &&
    !rank.percentile
  );
}

// Only a complete, first crossing for the same individual admits a
// direct game log. Other studies retain their linked evidence and ranges.
export function crossingSample(
  r: StudyResult,
  run: GameStage,
  s: GameStage,
  row: StudyRow,
  date: string,
  mark: string,
) {
  const b = s.boundary;
  const id = row.keys.player,
    n = row.values.games;
  if (
    !b ||
    typeof id !== "number" ||
    !row.labels.player ||
    !r.complete ||
    !r.membership_complete ||
    r.additional_possible_groups ||
    r.rank_complete === false ||
    r.stages.length !== 3 ||
    r.stages.some(
      (x) => !x.complete || !x.membership_complete || x.rank_complete === false,
    ) ||
    r.rows.length !== 1 ||
    (!r.support && (r.has_more || r.offset)) ||
    !row.evidence.eligibility_complete ||
    row.missing?.length ||
    (s.end_season && s.end_season !== s.season) ||
    s.player_ids?.length !== 1 ||
    s.player_ids[0] !== id ||
    !firstRunningWindow(run, id) ||
    typeof n !== "number" ||
    !Number.isSafeInteger(n) ||
    n <= 0 ||
    shortDate(date) === date ||
    !onSide(row.values.first_date, date, b.op) ||
    !onSide(row.values.last_date, date, b.op)
  )
    return;
  const inclusive = b.op === "ge" || b.op === "le";
  const when = shortDate(date);
  const phrase =
    b.op === "gt"
      ? "after reaching "
      : b.op === "lt"
        ? "before reaching "
        : b.op === "ge"
          ? "starting with the game when he reached "
          : "through the game when he reached ";
  return {
    stage: s,
    games: n,
    crossing: {
      phrase: phrase + mark + " on " + when,
      detail: when + " game " + (inclusive ? "included" : "excluded"),
    },
  };
}

// A linked appearance is not interchangeable with its parent milestone.
// Match the player's own boundary and enforce the original strictness.
export function matchesBoundary(s: GameStage, row: StudyRow, entry: Support) {
  const b = s.boundary;
  if (!b) return true;
  const date = row.context?.boundary_date;
  const links = entry.links?.filter((x) => x.stage === b.stage);
  if (
    typeof date !== "string" ||
    links?.length !== 1 ||
    !onSide(entry.game?.game_date, date, b.op)
  )
    return false;
  const point = links[0].row;
  return (
    point.keys.player === row.keys.player &&
    point.values[b.column] === date &&
    point.evidence?.eligibility_complete &&
    point.evidence.membership_complete &&
    !point.evidence.uncertain_measures.includes(b.column) &&
    !point.missing?.includes(b.column)
  );
}

const counts: Record<string, string> = {
  pts: "points",
  ast: "assists",
  reb: "rebounds",
  fg3m: "made threes",
  stl: "steals",
  blk: "blocks",
  minutes: "minutes",
  tov: "turnovers",
};
export function simpleSample(s: GameStage) {
  return !(
    s.bands?.length ||
    s.subtotals?.length ||
    s.grid ||
    s.opposed ||
    s.start_date ||
    s.end_date ||
    s.game_ids?.length ||
    s.team_ids?.length ||
    s.opponent_ids?.length ||
    s.compute?.length ||
    s.shots ||
    (s.basis && s.basis !== "game")
  );
}
export function runningTarget(run: GameStage) {
  if (
    run.window?.mode !== "running" ||
    run.steps?.length ||
    run.period ||
    run.member ||
    run.boundary ||
    run.having?.length !== 1 ||
    !simpleSample(run) ||
    run.minimums?.length ||
    run.window.after?.length ||
    run.window.min_age ||
    run.window.max_age ||
    run.window.max_gap
  )
    return;
  const target = run.having[0];
  const stat = counts[target.column.replace(/^total_/, "")];
  if (
    !target.column.startsWith("total_") ||
    !stat ||
    target.op !== "ge" ||
    typeof target.value !== "number" ||
    !(target.value > 0)
  )
    return;
  return {
    key: target.column,
    minimum: target.value,
    mark: amount(target.value) + " " + stat,
  };
}

// A zero-length final sample alone doesn't tell us whether a milestone
// was reached. Use the completed first-crossing and date stages. Neither
// the position nor the date of the crossing can be inferred from a count.
export function emptyMilestone(a: Facts) {
  const { source: r } = a;
  if (
    a.purpose !== "empty" ||
    !("view" in r) ||
    !a.generation ||
    !a.complete ||
    r.withheld?.length ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    r.support ||
    r.drill != null ||
    r.has_more ||
    r.offset
  )
    return;
  const stages = r.request.stages;
  const [run, dates, tail] = stages,
    [base, calendar, last] = r.stages;
  if (
    ![1, 2, 3].includes(stages.length) ||
    stages.at(-1)?.name !== r.view ||
    run.kind !== "games" ||
    run.subject === "team" ||
    run.end_season ||
    stages.length !== r.stages.length ||
    r.stages.some(
      (m, i) =>
        !m.complete ||
        !m.membership_complete ||
        m.rank_complete === false ||
        m.additional_possible_groups ||
        m.name !== stages[i].name ||
        m.kind !== stages[i].kind ||
        m.keys.join() !== (i ? "player" : "player,window") ||
        m.parents?.join() !== (i ? stages[i - 1].name : "") ||
        Object.entries(m.excluded).some(
          ([k, v]) =>
            v !== 0 &&
            (i !== 0 || !["calculated_filters", "below_cutoff"].includes(k)),
        ),
    )
  )
    return;
  const id = run.player_ids?.[0];
  const target = runningTarget(run);
  const who = playerName(a.identities, id);
  if (
    !who ||
    !id ||
    !target ||
    run.measures.join() !== target.key ||
    !firstRunningWindow(run, id) ||
    !base.rank_complete ||
    !Number.isSafeInteger(base.inputs) ||
    base.inputs < 1 ||
    (base.groups !== 0 && base.groups !== 1) ||
    (!tail && base.groups) ||
    base.groups +
      (base.excluded.calculated_filters ?? 0) +
      (base.excluded.below_cutoff ?? 0) !==
      base.inputs
  )
    return;
  if (
    dates &&
    (dates.kind !== "summary" ||
      dates.source !== run.name ||
      dates.by.join() !== "player" ||
      dates.metrics.length !== 1 ||
      dates.metrics[0].op !== "min" ||
      dates.metrics[0].column !== "last_date" ||
      dates.metrics[0].weight ||
      dates.compute?.length ||
      dates.having?.length ||
      dates.rank ||
      dates.count_empty ||
      calendar.inputs !== base.groups ||
      calendar.groups !== base.groups)
  )
    return;
  let side = "after";
  if (tail) {
    if (
      tail.kind !== "games" ||
      dates.kind !== "summary" ||
      tail.subject === "team" ||
      !simpleSample(tail) ||
      tail.by?.join() !== "player" ||
      tail.season !== run.season ||
      tail.season_type !== run.season_type ||
      tail.end_season ||
      tail.player_ids?.length !== 1 ||
      tail.player_ids[0] !== id ||
      tail.window ||
      tail.period ||
      tail.steps?.length ||
      tail.member ||
      tail.rank ||
      tail.having?.length ||
      tail.minimums?.length ||
      last.groups ||
      last.inputs ||
      !a.measures.length ||
      tail.boundary?.stage !== dates.name ||
      tail.boundary.column !== dates.metrics[0].id ||
      tail.boundary.on.player !== "player" ||
      Object.keys(tail.boundary.on).length !== 1 ||
      !["gt", "lt"].includes(tail.boundary.op)
    )
      return;
    if (tail.boundary.op === "lt") side = "before";
  }
  const mark = target.mark;
  return {
    who,
    finding: tail
      ? a.measures.map((c) => c.label).join(" · ") +
        " " +
        side +
        " the milestone"
      : "Season milestone",
    title: base.groups
      ? "No games " + side + " reaching " + mark
      : "Did not reach " + mark,
    scope:
      run.season.replace("-", "–") +
      " " +
      run.season_type.toLowerCase() +
      " · " +
      plural(base.inputs, "game"),
    notices: a.notices.filter(
      (t) => !tagged(r, t, "window_dates", "population"),
    ),
  };
}

// A first qualifying running total and its minimum date are two views of
// the same milestone. Resolve each from just that step and its sources.
export function milestoneStep(r: StudyResult): StudyStory | undefined {
  if (
    !r.request.stages.some(
      (s) => s.kind === "games" && s.window?.mode === "running",
    )
  )
    return;
  const row = r.rows[0],
    id = row?.keys?.player;
  if (
    (!r.support && (r.has_more || r.offset)) ||
    r.group_count !== 1 ||
    !r.complete ||
    !r.membership_complete ||
    r.additional_possible_groups ||
    r.rank_complete === false ||
    r.rows.length !== 1 ||
    typeof id !== "number" ||
    !row.labels.player ||
    !row.evidence.eligibility_complete ||
    !row.evidence.membership_complete ||
    row.missing.length ||
    row.evidence.uncertain_measures.length
  )
    return;
  const sources = contributingStages(r);
  const [run, dates] = sources;
  if (
    sources.length > 2 ||
    run?.kind !== "games" ||
    (run.subject && run.subject !== "player") ||
    (run.end_season && run.end_season !== run.season) ||
    !firstRunningWindow(run, id) ||
    sources.some((s) => {
      const meta = r.stages.find((x) => x.name === s.name);
      return (
        !meta?.complete ||
        !meta.membership_complete ||
        meta.rank_complete === false ||
        meta.groups !== 1 ||
        meta.additional_possible_groups
      );
    })
  )
    return;
  const target = runningTarget(run);
  if (!target || run.measures.join() !== target.key) return;
  const { key, mark, minimum } = target;
  const who = String(row.labels.player);
  const base = {
    identity: row,
    displayName: who,
    milestone: mark,
    tableTitle: "Milestone",
  };
  if (dates) {
    if (
      dates.kind !== "summary" ||
      dates.source !== run.name ||
      dates.by.join() !== "player" ||
      dates.rank ||
      dates.compute?.length ||
      dates.having?.length ||
      dates.metrics.length !== 1 ||
      dates.metrics[0].op !== "min" ||
      dates.metrics[0].column !== "last_date"
    )
      return;
    const date = row.values[dates.metrics[0].id];
    if (typeof date !== "string" || shortDate(date) === date) return;
    const [value, unit] = shortDate(date).split(", ");
    const source = r.support?.links[0];
    if (r.support) {
      if (
        !source ||
        r.support.linked_groups !== 1 ||
        r.support.links.length !== 1 ||
        source.stage !== run.name ||
        source.row.keys.player !== id ||
        source.row.labels.player !== who ||
        source.row.values.last_date !== date
      )
        return;
    }
    if (!source)
      return {
        ...base,
        heading: "Reached " + mark,
        value,
        unit,
        sentence: who + " reached " + mark + " on " + shortDate(date) + ".",
      };
  }
  const source = dates ? r.support?.links[0]?.row : row;
  if (!source) return;
  const { games, slots, first_date: start, last_date: end } = source.values,
    total = source.values[key];
  if (
    source.rank !== 1 ||
    source.tied !== 1 ||
    !source.evidence.position_complete ||
    !source.evidence.ties_complete ||
    !source.evidence.membership_complete ||
    !source.evidence.eligibility_complete ||
    source.missing.length ||
    source.evidence.uncertain_measures.length ||
    typeof games !== "number" ||
    games !== slots ||
    !Number.isSafeInteger(games) ||
    games <= 0 ||
    typeof total !== "number" ||
    total < minimum ||
    (!dates && !r.columns[key]?.unit) ||
    typeof start !== "string" ||
    typeof end !== "string" ||
    start > end ||
    shortDate(start) === start ||
    shortDate(end) === end ||
    !source.keys.window ||
    source.context.window_end !== end ||
    source.context.window_start !== start ||
    (r.support &&
      !r.offset &&
      r.support.records[0]?.game?.game_id !== source.keys.window)
  )
    return;
  const [day, year] = shortDate(end).split(", ");
  return {
    ...base,
    gameSample: { stage: run, games },
    heading: dates ? "Reached " + mark : "Through " + shortDate(end),
    value: dates ? day : amount(total),
    unit: dates ? year : r.columns[key].unit,
    sentence:
      "It took " +
      who +
      " " +
      plural(games, "game") +
      " to reach " +
      mark +
      " in the " +
      run.season.replace("-", "–") +
      " " +
      run.season_type.toLowerCase() +
      ".",
  };
}

// Support is paged separately from the statistical result. Retain the
// parent's finding only for the sole group and its own appearance drill.
export function supportingStory(r: StudyResult, story?: StudyStory) {
  const sample = story?.gameSample;
  const detail = r.support;
  if (
    !sample ||
    !detail ||
    detail.scope ||
    r.drill !== 0 ||
    r.group_count !== 1 ||
    r.rows.length !== 1 ||
    r.stages.find((s) => s.name === r.view)?.groups !== 1 ||
    detail.count !== sample.games ||
    !detail.records.length ||
    r.offset + detail.records.length > detail.count ||
    r.has_more !== r.offset + detail.records.length < detail.count
  )
    return;
  const row = r.rows[0];
  const key = sample.stage.subject ?? "player";
  const seen = new Set<string>();
  for (const entry of detail.records) {
    const g = entry.game;
    if (
      !g?.game_id ||
      seen.has(g.game_id) ||
      entry.action ||
      entry.rating ||
      entry.stage !== sample.stage.name ||
      g.stats?.season !== sample.stage.season ||
      (key === "player"
        ? g.player_id !== row.keys.player || g.player_name !== row.labels.player
        : g.team_id !== row.keys.team || g.team_abbr !== row.labels.team) ||
      !matchesBoundary(sample.stage, row, entry)
    )
      return;
    seen.add(g.game_id);
  }
  return story;
}
