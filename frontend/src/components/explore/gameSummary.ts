import type { Sample } from "./answer";
import { creditNoun } from "../../api/metricTerms";
import { nouns } from "./linePhrase";
import { circumstance } from "./answerSplit";
import { format } from "../../lib/studyDisplay";
import type {
  StudyResult,
  GameStage,
  StudyRow,
  SummaryStage,
  Aggregate,
} from "../../api/study";
import catalog from "../../api/statLines.json";
import { amount, basketballNumber, signedText } from "../../lib/resultDisplay";
import {
  studyScoreField,
  scoreField,
  scoreFieldLabel,
} from "../../lib/scoreField";
import { matchupStat } from "../../lib/search";
import { labels } from "./split";
import type { Measure, Reading } from "./answerMeasures";
import { singleChain, trialSummary } from "./studyFrequency";

type Output = Measure & { read: (row: StudyRow) => Reading };

// A summary alias has no inherent unit, role or precision. Only a
// reduction of one recorded total per game establishes these meanings.
function output(
  r: StudyResult,
  s: GameStage,
  m: Aggregate,
): Output | undefined {
  const { column, id: key, op } = m,
    col = r.columns[key];
  if (
    !col ||
    m.weight ||
    !column ||
    !s.measures.includes(column) ||
    !column.startsWith("total_") ||
    col.denominator ||
    op === "count" ||
    op === "distinct"
  )
    return;
  const input = catalog[column as keyof typeof catalog];
  const score = studyScoreField(s, column, col);
  if (!score && (input?.calculation !== "total" || input.unit !== col.unit))
    return;
  const metric = score?.metric ?? input.metric,
    unit = col.unit;
  const rawName = scoreField(metric) ?? matchupStat(metric);
  const basis =
    op === "mean"
      ? "average"
      : op === "median"
        ? "median"
        : op === "sd"
          ? "deviation"
          : "total";
  const mark = op === "max" ? "high" : op === "min" ? "low" : undefined;
  const gameMark: Measure["gameMark"] = mark && {
    kind: mark,
    stat: rawName,
    short: (mark === "high" ? "High " : "Low ") + rawName,
  };
  const label =
    op === "mean"
      ? (scoreFieldLabel(metric, basis) ?? labels[metric] ?? "Avg " + rawName)
      : op === "sd"
        ? rawName + " SD"
        : gameMark
          ? "Single-game " + gameMark.kind + " · " + rawName
          : (op === "median" ? "Median " : "Total ") + rawName;
  const signed =
    metric === "plus_minus" ||
    metric === "margin" ||
    metric === "rest_advantage";
  const integral = score || input.precision === 0;
  return {
    key,
    metric,
    label,
    unit,
    basis,
    precision: col.precision,
    derived: true,
    gameMark,
    read(x) {
      const raw = x.values[key];
      if (
        typeof raw !== "number" ||
        !Number.isFinite(raw) ||
        ((!signed || op === "sd") && raw < 0) ||
        (integral &&
          op !== "mean" &&
          op !== "sd" &&
          !Number.isSafeInteger(raw * (op === "median" ? 2 : 1)))
      )
        return { raw: null, text: "Unavailable", uncertain: true };
      const text =
        op === "mean" || (metric === "minutes" && op !== "sd" && op !== "sum")
          ? basketballNumber(raw)
          : op === "sd" && Math.abs(raw) >= 0.005
            ? format(raw, unit, col.precision)
            : amount(raw);
      return {
        raw,
        text: signed && op !== "sd" ? signedText(raw, text) : text,
        uncertain: false,
      };
    },
  };
}
// Only game-grain reductions carry this meaning. Other summary columns
// can be named identically without representing an individual game.
function extremeFinding(
  r: StudyResult,
  s: GameStage,
  t: SummaryStage,
  c: Output,
) {
  const extreme = c.gameMark?.kind;
  const d = t.by.find((k) => k !== (s.subject ?? "player"));
  const noun = nouns[c.metric];
  if (
    !d ||
    !extreme ||
    !noun ||
    r.offset ||
    r.has_more ||
    r.rows.length !== r.group_count
  )
    return;
  // Use the planner’s ordered references so prose, table and card agree
  // even when the source partitions arrived in a different order.
  return (name: string, points: readonly { x: Sample }[]) => {
    if (points.length !== r.group_count) return;
    const readings = points.map(({ x }) => ({
      v: x.values[c.key],
      when: circumstance[String(x.groups[d])],
    }));
    if (readings.some(({ v }) => !v || v.uncertain || v.raw == null)) return;
    if (
      ["venue", "outcome", "role"].includes(d) &&
      readings.every((x) => x.when)
    ) {
      const detail = new Intl.ListFormat("en").format(
        readings.map(
          ({ v, when }) => v.text + " " + creditNoun(noun, v.raw!) + " " + when,
        ),
      );
      return name + " had a single-game " + extreme + " of " + detail + ".";
    }
    if (readings.length < 2) return;
    const sorted = readings.map((x) => x.v).sort((x, y) => x.raw! - y.raw!);
    const first = sorted[0],
      last = sorted.at(-1)!;
    if (first.text === last.text) return;
    return (
      "The single-game " +
      extreme +
      "s ranged from " +
      first.text +
      " to " +
      last.text +
      " " +
      noun +
      "."
    );
  };
}
function statistics(r: StudyResult, s: GameStage, t: SummaryStage) {
  if (
    s.compute?.length ||
    t.compute?.length ||
    !s.measures.length ||
    t.metrics.length < 2 ||
    !s.measures.every((k) => t.metrics.some((m) => m.column === k))
  )
    return;
  const count = t.metrics.find((m) => m.op === "count");
  if (
    !count ||
    count.weight ||
    count.column ||
    r.columns[count.id]?.unit !== "rows"
  )
    return;
  const measures = t.metrics
    .filter((m) => m !== count)
    .map((m) => output(r, s, m));
  if (!measures.every((m): m is Output => !!m)) return;
  const headers = new Map([
    [count.id, "GP"],
    ...measures.map((m) => [m.key, m.label] as const),
  ]);
  if (headers.size !== t.metrics.length) return;
  return {
    measures,
    games: count.id,
    headers,
    fieldWarning: undefined,
    finding: extremeFinding(r, s, t, measures[0]),
  };
}

// A summary may discard dates while retaining a complete partition by
// month, season, opponent or category. Never project the count of source
// rows onto games without validating that grain and every reduction.
export function gameSummary(r: StudyResult) {
  const [s, t] = r.request.stages;
  const field =
    t?.kind === "summary" &&
    t.by?.length === 1 &&
    s?.kind === "games" &&
    t.by[0] === (s.subject ?? "player") &&
    r.group_count > 1;
  if (
    !r.generation ||
    r.support ||
    r.drill != null ||
    (!r.complete && !field) ||
    !r.membership_complete ||
    r.withheld?.length ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    !r.rows.length ||
    r.request.stages.length !== 2 ||
    s.kind !== "games" ||
    t.kind !== "summary" ||
    t.name !== r.view ||
    t.source !== s.name ||
    s.name === t.name ||
    t.count_empty ||
    (!field && t.by?.length !== 2) ||
    t.having?.length ||
    t.rank ||
    s.rank ||
    s.shots ||
    s.period ||
    s.window ||
    s.opposed ||
    s.boundary ||
    s.grid ||
    s.minimums?.length ||
    s.having?.length ||
    s.game_ids?.length ||
    s.member ||
    s.subtotals?.length ||
    s.bands?.length ||
    (s.basis && s.basis !== "game") ||
    s.steps?.some((x) => "last" in x) ||
    r.stages.length !== 2 ||
    (r.complete && !singleChain(r)) ||
    r.stages[1].groups !== r.group_count
  )
    return;
  const who = s.subject ?? "player",
    ids = who === "player" ? s.player_ids : s.team_ids;
  if (field) {
    if (
      (who === "team" && s.player_ids?.length) ||
      s.by?.length !== 2 ||
      !s.by.includes("game") ||
      !s.by.includes(who) ||
      new Set(r.rows.map((row) => row.keys[who])).size !== r.rows.length ||
      r.rows.some(
        (row) =>
          !row.labels[who] ||
          typeof row.keys[who] !== "number" ||
          (ids?.length && !ids.includes(Number(row.keys[who]))) ||
          row.rank != null,
      )
    )
      return;
    const summary = trialSummary(r, s, t, true);
    if (summary) return { source: s, ...summary };
    return;
  }
  const dimension = t.by.find((k) => k !== who);
  if (
    !dimension ||
    !["month", "season", "opponent", "venue", "role", "outcome"].includes(
      dimension,
    ) ||
    !t.by.includes(who) ||
    ids?.length !== 1 ||
    (who === "team" && s.player_ids?.length) ||
    s.by?.length !== 3 ||
    !s.by.includes("game") ||
    !s.by.every((k) => k === "game" || t.by.includes(k)) ||
    new Set(s.by).size !== s.by.length ||
    new Set(r.rows.map((x) => x.keys[dimension])).size !== r.rows.length
  )
    return;
  const summary = trialSummary(r, s, t) ?? statistics(r, s, t);
  if (!summary) return;
  let games = 0;
  for (const x of r.rows) {
    const count = x.values[summary.games];
    if (
      x.keys[who] !== ids[0] ||
      !x.labels[who] ||
      x.keys[dimension] == null ||
      x.context.empty ||
      x.missing?.length ||
      !x.evidence.membership_complete ||
      !x.evidence.eligibility_complete ||
      x.evidence.uncertain_measures.length ||
      Object.keys(x.evidence.value_ranges).length ||
      x.evidence.outcomes?.length ||
      typeof count !== "number" ||
      count < 1 ||
      !Number.isSafeInteger(count) ||
      summary.measures.some((m) => m.read(x).uncertain)
    )
      return;
    games += count;
  }
  const full = !r.has_more && !r.offset && r.rows.length === r.group_count;
  const total = r.stages[0].groups;
  if (full ? games !== total : games + r.group_count - r.rows.length > total)
    return;
  return { source: s, ...summary };
}
