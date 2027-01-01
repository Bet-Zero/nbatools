import { clubSeries, seriesReading } from "../../lib/clubSeries";
import { basketballNumber } from "../../lib/resultDisplay";
import { summaryTerms } from "../../lib/summaryTerms";
import { changePlan } from "./changeRank";
import { creditRatio } from "../../lib/creditRatio";
import { barDomain, unitBasis } from "../../lib/quantities";
import { studyGameField } from "../../lib/studyGameField";
import { gameProjection } from "./studyProjection";
import { labels } from "./split";
import { outcomeLabel } from "./outcome";
import { doubleFigures } from "./studyRoster";
import { comparisonBasis } from "./studyPair";
import { contributingStages, terminalFields } from "../../lib/studies";
import { attendanceFor } from "../../lib/missedGames";
import type { StudyResult, StudyRow } from "../../api/study";
import {
  name,
  columnLabel,
  sampleField,
  studyField,
  format,
  possibilities,
} from "../../lib/studyDisplay";
import { sideLabel } from "./studyContext";

// A derive step keeps its input columns. A match prefixes each side.
// Follow only the current view's dependencies, never a later step or a sort.
function outputKeys(r: StudyResult) {
  const byStage = new Map<string, string[]>();
  for (const s of contributingStages(r)) {
    const formulas = s.compute ?? [];
    const source = (id: string) => byStage.get(id) ?? [];
    const base =
      s.kind === "derive"
        ? source(s.source)
        : s.kind === "match"
          ? [s.left, s.right].flatMap((k) =>
              source(k).map((id) => k + "." + id),
            )
          : s.kind === "summary"
            ? s.metrics.map((m) => m.id)
            : (s.measures ?? []);
    byStage.set(s.name, terminalFields(base, formulas));
  }
  return byStage.get(r.view) ?? [];
}

/** An explicit rank comes first. Otherwise feature the final outputs before
 * the measures used to compute them, independent of formula evaluation order. */
export function studyMeasures(r: StudyResult, priority?: string[]) {
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  const changes = changePlan(r, stage);
  const series = clubSeries(r);
  const projection = stage.kind === "derive" ? gameProjection(r) : undefined;
  const formulas = projection?.compute ?? stage.compute ?? [];
  const terminal = projection
    ? terminalFields(projection.source.measures, formulas)
    : outputKeys(r);
  const attendance = attendanceFor(r);
  const valid = (k?: string): k is string => !!k && !!r.columns[k];
  const outputs = [
    ...new Set(
      [
        attendance?.rate,
        stage.rank?.column,
        ...(stage.rank?.percentile ? ["percentile"] : []),
        ...(priority ?? []).filter((id) => terminal.includes(id)),
        ...terminal,
      ].filter(valid),
    ),
  ];
  const main = formulas.find((m) => m.id === outputs[0]);
  const operands =
    main?.args?.filter((x): x is string => typeof x === "string") ?? [];
  const support = [
    ...(attendance
      ? [attendance.missed, attendance.played, attendance.eligible]
      : []),
    ...operands,
    ...operands.flatMap((k) => {
      const [scope, id] = k.split(".");
      const source = r.request.stages.find((s) => s.name === scope);
      if (source?.kind !== "summary") return [];
      const weight = source.metrics.find((m) => m.id === id)?.weight;
      return weight ? [scope + "." + weight] : [];
    }),
    ...Object.keys(r.columns).filter((k) => k.endsWith(".games")),
    ...formulas.map((m) => m.id),
  ];
  const paired =
    main &&
    ["difference", "change", "share"].includes(main.op) &&
    !creditRatio(projection?.source ?? stage, main.id, r.columns, formulas);
  const pair = comparisonBasis(r);
  const preferred = pair
    ? pair.match.rank
      ? [pair.delta, pair.left, pair.right]
      : [pair.left, pair.right, pair.delta]
    : attendance
      ? [
          attendance.rate,
          attendance.missed,
          attendance.played,
          attendance.eligible,
        ]
      : paired && outputs.length === 1 && operands.length === 2
        ? [main.id, ...operands, ...outputs]
        : outputs;
  const ordered = [
    ...new Set([...preferred, ...support, ...Object.keys(r.columns)]),
  ].filter((k) => {
    if (!valid(k)) return false;
    const helper = sampleField(r, k);
    return (
      !helper ||
      !!(helper === "games" && (stage.rank?.column === k || k.includes(".")))
    );
  });
  // Keep both sides of a comparison together. Mere arithmetic inputs have
  // their own columns and must not compete with the answer for card space.
  const keys =
    outputs.length && !attendance
      ? ordered.filter((k) => preferred.includes(k))
      : ordered;
  return {
    source: r,
    series,
    games: sampleField(r, "games"),
    endpoints: sampleField(r, "first_date") && sampleField(r, "last_date"),
    summary: stage.kind === "summary" ? summaryTerms(r) : undefined,
    keys:
      changes?.keys ??
      (series?.stage.kind === "summary" ? series.outputs : keys),
    ordered:
      series?.stage.kind === "summary"
        ? [...new Set([series.games, ...series.outputs, ...ordered])]
        : changes
          ? [...new Set([...changes.keys, ...ordered])]
          : ordered,
    main,
    pair,
    projection,
    changes,
  };
}

export type Outputs = ReturnType<typeof studyMeasures>;

// Column meaning comes from the definition. The visible rows can differ
// for sorting, drill selection or export. Never carry row precision,
// ranks or memberships from a different sample through this binding.
export function outputsFor(r: StudyResult, known?: Outputs) {
  if (!known) return studyMeasures(r);
  const { source } = known;
  return source.request === r.request &&
    source.generation === r.generation &&
    source.columns === r.columns &&
    source.view === r.view
    ? known
    : studyMeasures(r);
}

/** Only sources of this step belong on the card. In particular a link to
 * the earlier sample must not take its dates from the comparison step. */
export function studyPeriod(r: StudyResult) {
  const periods = new Set<string>();
  for (const stage of contributingStages(r)) {
    if ("season" in stage && stage.season) {
      const season = [stage.season, stage.end_season]
        .filter(Boolean)
        .join(" through ");
      periods.add([season, stage.season_type].filter(Boolean).join(" "));
    }
  }
  return [...periods].join(" · ");
}

export function studyValue(
  r: StudyResult,
  row: StudyRow,
  k: string,
  known?: Outputs,
) {
  const c = r.columns[k],
    e = row.evidence;
  if (e.uncertain_measures.includes(k))
    return possibilities(r, row, k) ?? "No exact value";
  if (row.missing.includes(k)) return "Missing";
  if (row.values[k] == null) return row.context.empty ? "—" : "Undefined";
  const series = known ? outputsFor(r, known).series : clubSeries(r);
  const spec = series?.stage.kind === "summary" && series.columns.get(k);
  if (spec) return seriesReading(r, spec)(row)?.text ?? "Unverified";
  const value = row.values[k];
  const record = c.unit === "W/rows" && summaryTerms(r)?.record;
  if (record && record.key === k && record.verified(row))
    return format(value, "fraction", c.precision);
  if (
    c.unit !== "fraction" &&
    typeof value === "number" &&
    r.request.stages.at(-1)?.kind === "summary" &&
    summaryTerms(r)?.field(k)?.source.op === "mean"
  )
    return basketballNumber(value);
  return format(value, c.unit, c.precision);
}

// In a verified first crossing the appearance clock is exactly GP.
// Keep the raw clock and rank in the structured result.
export function studyColumns(
  r: StudyResult,
  milestone?: string,
  outputs?: Outputs,
) {
  const { pair, ordered, games } = outputsFor(r, outputs);
  const windowClock = r.columns.slots && studyField(r, "slots").clock;
  const comparison = pair && [pair.left, pair.right];
  return [
    ...new Set([
      ...(pair && comparison
        ? pair.match.rank
          ? [pair.delta, ...comparison, pair.ga, pair.gb]
          : [pair.ga, ...comparison, pair.delta, pair.gb]
        : []),
      ...(games ? [games] : []),
      ...ordered,
      ...Object.keys(r.columns).filter((k) => !windowClock || k !== "slots"),
      ...(windowClock ? ["slots"] : []),
    ]),
  ].filter(
    (k) => k in r.columns && !(milestone && windowClock && k === "slots"),
  );
}

/** Translate a weighted benchmark back to the measure that was averaged.
 * Never call a user-defined or restricted population the whole league. */
export function studyLabel(
  r: StudyResult,
  key: string,
  field = studyField(r, key),
) {
  const [prefix, id] = key.split(".");
  const label = columnLabel(r, key, field);
  const stage = r.request.stages.find((s) => s.name === r.view);
  if (
    stage?.compute?.some((c) => c.id === key && c.op === "sum") &&
    r.columns[key]?.unit.endsWith("/G")
  )
    return r.columns[key].unit;
  if (!id || stage?.kind !== "match" || attendanceFor(r)) return label;
  const base = r.request.stages.find((s) => s.name === stage.right);
  if (stage.mode !== "benchmark" || base?.kind !== "summary")
    return label.replace(/^[^.·]+ · /, () => sideLabel(r, prefix) + " · ");
  if (prefix === stage.left) return label.replace(/^[^.·]+ · /, "Selected · ");
  if (prefix !== base.name) return label;
  const metric = base.metrics.find((m) => m.id === id);
  const playerKey = stage.left + "." + metric?.column;
  const stat = r.columns[playerKey]
    ? studyField(r, playerKey).caption
    : label.split(" · ").at(-1);
  const unit =
    metric?.op === "sum" && metric.column === "games" ? "appearances" : stat;
  return "Benchmark · " + unit;
}

export function studyHeader(
  r: StudyResult,
  k: string,
  compact = true,
  outputs?: Outputs,
) {
  const field = studyField(r, k);
  const change =
    outputs?.source.request === r.request &&
    outputs.source.generation === r.generation &&
    outputs.changes?.labels[k];
  if (change) return { label: change };
  const label = compact ? studyLabel(r, k, field) : columnLabel(r, k, field);
  const { unit, clock, stat } = field;
  if (!compact) return { label, unit };
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  if (k === "percentile" && stage.rank?.percentile && unit === "fraction")
    return { label: "Percentile" };
  if (
    (field.summary || field.distinct || field.grouped) &&
    !field.owners.length
  )
    return { label };
  const score = stage.kind === "games" && studyGameField(stage, k, r.columns);
  if (score) return { label: score.label };
  if (
    k === "intervals" &&
    stage.kind === "games" &&
    studyGameField(stage, "avg_gap", r.columns)
  )
    return { label: "Intervals" };
  if (stage.kind === "games" && stage.period && stage.measures.includes(k)) {
    const outcome = outcomeLabel(k, stage.period);
    if (outcome) return { label: outcome };
  }
  if (stage.rank?.column === k && doubleFigures(stage))
    return { label: "Stats at 10+" };
  const caption = (outputs ? outputsFor(r, outputs).pair : comparisonBasis(r))
    ?.captions[k];
  if (caption) return { label: caption };
  if (attendanceFor(r) || clock) return { label };
  if (k.includes(".") && (unit === "date" || unit === "games"))
    return { label };
  if (k === "games" && sampleField(r, k)) return { label: "GP" };
  if (k === "total_minutes" && unit === "min") return { label: "Total MIN" };
  if (k === "total_team_pts" && unit === "PTS") return { label: "Team PTS" };
  if (k.startsWith("total_") && k.slice(6).toUpperCase() === unit)
    return { label: "Total " + unit };
  if (
    !k.includes(".") &&
    stat?.calculation === "average" &&
    unit.endsWith("/G") &&
    labels[stat.metric]
  )
    return { label: labels[stat.metric] };
  const redundant =
    unit.toLowerCase() === label.toLowerCase() ||
    unit === "fraction" ||
    unit === "tests" ||
    (unit.endsWith("/G") && label.endsWith("per game")) ||
    (unit === "date" && label.toLowerCase().includes("date"));
  return {
    label: label.replace(/^./, (c) => c.toUpperCase()),
    unit: redundant ? undefined : unit,
  };
}

function bar(r: StudyResult, row: StudyRow, key: string, label: string) {
  const column = r.columns[key];
  const n = row.values[key];
  const path = key.split(".");
  const id = path.pop()!;
  const stage = r.request.stages.find((s) => s.name === (path[0] ?? r.view));
  const aggregate =
    stage?.kind === "summary"
      ? stage.metrics.find((m) => m.id === id)
      : undefined;
  const weight = aggregate?.weight;
  const countKey = [...path, weight ?? "games"].join(".");
  const rateCount = row.rate_inputs[key]?.[1];
  const count = rateCount ?? row.values[countKey];
  const countUnit =
    rateCount != null
      ? column.denominator?.toUpperCase()
      : weight === "games"
        ? "appearances"
        : r.columns[countKey]?.unit;
  const source = aggregate?.op === "mean" ? aggregate.column : id;
  if (
    !column ||
    !countUnit ||
    !source ||
    typeof n !== "number" ||
    typeof count !== "number" ||
    !count ||
    row.context.empty ||
    row.missing.includes(key) ||
    row.evidence.uncertain_measures.length
  )
    return;
  return {
    key,
    countKey: rateCount == null ? countKey : undefined,
    label,
    n,
    source,
    count: count.toLocaleString("en-US") + " " + countUnit,
    unit: column.unit,
    precision: column.precision,
  };
}

/** Same measure between complete groups, or the two observed operands of
 * a difference. Neither a partial page nor a possible history is a baseline. */
export function studyScale(r: StudyResult, outputs?: Outputs) {
  if (!r.complete || !r.membership_complete || !r.rows.length) return;
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  const row = r.rows[0];
  const {
    ordered: [primary],
    main,
  } = outputsFor(r, outputs);
  if (!primary) return;
  const formula =
    main && (main.op === "difference" || main.op === "change")
      ? main
      : undefined;
  const [left, right] = formula?.args ?? [];
  const single = r.drill != null || r.group_count === 1;
  const pair =
    single &&
    typeof left === "string" &&
    typeof right === "string" &&
    !!r.columns[left] &&
    !!r.columns[right];
  const data = pair
    ? [
        bar(r, row, left, studyLabel(r, left)),
        bar(r, row, right, studyLabel(r, right)),
      ]
    : !single &&
        !stage.rank &&
        r.rows.length === r.group_count &&
        r.rows.length === 2
      ? r.rows.map((x) =>
          bar(r, x, primary, name(x) + " · " + columnLabel(r, primary)),
        )
      : [];
  const [a, b] = data;
  if (
    !a ||
    !b ||
    a.source !== b.source ||
    a.unit !== b.unit ||
    a.label === b.label
  )
    return;
  const domain = barDomain([a.n, b.n], unitBasis(a.unit));
  const { low, high } = domain;
  const number = (n: number) =>
    format(n, a.unit, Math.max(a.precision, b.precision));
  const exact = a.n !== b.n && number(a.n) === number(b.n);
  const show = (n: number) =>
    exact
      ? ["fraction", "relative change"].includes(a.unit)
        ? n * 100 + "%"
        : String(n)
      : number(n);
  return {
    domain,
    covered: pair ? [a.key, b.key, a.countKey, b.countKey] : [],
    bars: [a, b].map((m) => ({
      ...m,
      value: show(m.n),
    })),
    range: show(low) + " to " + show(high),
    direction: a.n === b.n ? "Tied" : (a.n > b.n ? a : b).label + " higher",
  };
}
