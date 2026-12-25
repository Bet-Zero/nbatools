import { attendanceFor } from "../../lib/missedGames";
import type { StudyResult, StudyRow } from "../../api/study";
import { name, columnLabel, format } from "../../lib/studyDisplay";
import { sideLabel } from "./studyContext";

export function featured(r: StudyResult) {
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  const columns = Object.keys(r.columns);
  const formulas = stage.compute ?? [];
  // A winning margin needs the two sides of the comparison, even if a
  // matched stage has dozens of intervening source columns.
  const main = formulas.find((m) => m.id === stage.rank?.column) ?? formulas[0];
  const operands =
    main?.args?.filter((x): x is string => typeof x === "string") ?? [];
  const a = attendanceFor(r);
  const preferred = [
    ...(a ? [a.rate, a.missed, a.played, a.eligible] : []),
    stage.rank?.column,
    ...(stage.rank?.percentile ? ["percentile"] : []),
    main?.id,
    ...operands,
    ...formulas.map((m) => m.id),
    ...operands.flatMap((k) => {
      const [scope, id] = k.split(".");
      const source = r.request.stages.find((s) => s.name === scope);
      if (source?.kind !== "summary") return [];
      const weight = source.metrics.find((m) => m.id === id)?.weight;
      return weight ? [scope + "." + weight] : [];
    }),
    ...columns.filter((k) => k.endsWith(".games")),
    ...(stage.kind === "games" || stage.kind === "ratings"
      ? stage.measures
      : stage.kind === "summary"
        ? stage.metrics.map((m) => m.id)
        : []),
  ];
  return [...new Set([...preferred, ...columns])].filter(
    (k): k is string =>
      !!k &&
      !!r.columns[k] &&
      !["first_date", "last_date", "games"].includes(k),
  );
}

/** Only sources of this step belong on the card. In particular a link to
 * the earlier sample must not take its dates from the comparison step. */
export function studyPeriod(r: StudyResult) {
  const keep = new Set([r.view]);
  const periods = new Set<string>();
  for (const stage of r.request.stages.slice().reverse()) {
    if (!keep.has(stage.name)) continue;
    if ("source" in stage) keep.add(stage.source);
    if (stage.kind === "match") {
      keep.add(stage.left);
      keep.add(stage.right);
    }
    if ("season" in stage && stage.season) {
      const season = [stage.season, stage.end_season]
        .filter(Boolean)
        .join(" through ");
      periods.add([season, stage.season_type].filter(Boolean).join(" "));
    }
  }
  return [...periods].reverse().join(" · ");
}

export function studyColumns(r: StudyResult) {
  return [
    ...new Set(["games", ...featured(r), ...Object.keys(r.columns)]),
  ].filter((k) => k in r.columns);
}

/** Translate a weighted benchmark back to the measure that was averaged.
 * Never call a user-defined or restricted population the whole league. */
export function studyLabel(r: StudyResult, key: string) {
  const [prefix, id] = key.split(".");
  const label = columnLabel(r, key);
  const stage = r.request.stages.find((s) => s.name === r.view);
  if (!id || stage?.kind !== "match" || attendanceFor(r)) return label;
  const base = r.request.stages.find((s) => s.name === stage.right);
  if (stage.mode !== "benchmark" || base?.kind !== "summary")
    return label.replace(/^[^.·]+ · /, () => sideLabel(r, prefix) + " · ");
  if (prefix === stage.left) return label.replace(/^[^.·]+ · /, "Selected · ");
  if (prefix !== base.name) return label;
  const metric = base.metrics.find((m) => m.id === id);
  const playerKey = stage.left + "." + metric?.column;
  const stat = r.columns[playerKey]?.label ?? label.split(" · ").at(-1);
  const unit =
    metric?.op === "sum" && metric.column === "games" ? "appearances" : stat;
  return "Benchmark · " + unit;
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
export function studyScale(r: StudyResult) {
  if (!r.complete || !r.membership_complete || !r.rows.length) return;
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  const row = r.rows[0];
  const primary = featured(r)[0];
  if (!primary) return;
  const formula = stage.compute?.find(
    (f) => f.op === "difference" || f.op === "change",
  );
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
  const low = Math.min(0, a.n, b.n),
    high = Math.max(0, a.n, b.n);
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
    covered: pair ? [a.key, b.key, a.countKey, b.countKey] : [],
    bars: [a, b].map((m) => ({
      ...m,
      value: show(m.n),
      start: (100 * (Math.min(0, m.n) - low)) / (high - low || 1),
      size: (100 * Math.abs(m.n)) / (high - low || 1),
    })),
    range: show(low) + " to " + show(high),
    direction: a.n === b.n ? "Tied" : (a.n > b.n ? a : b).label + " higher",
  };
}
