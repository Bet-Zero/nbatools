import { agreesAtSource } from "../../api/derivedEvidence";
import { appearanceUnit, creditText } from "../../lib/resultDisplay";
import { seriesReading } from "../../lib/clubSeries";
import { periodCaption } from "../../api/metricTerms";
import { calculatedField } from "../../lib/calculatedField";
import type { counter } from "./countedOutcome";
import {
  creditRatio,
  ratioInputs,
  type CreditRatio,
} from "../../lib/creditRatio";
import { openField, sampleKeys } from "../../lib/search";
import { distribution } from "../../lib/studyGameField";
import {
  dateCredit,
  studyGameField,
  gapIntervals,
} from "../../lib/studyGameField";
import { contextLabel, gameContext } from "../../lib/gameContext";
import { scoreFieldLabel } from "../../lib/scoreField";
import { attemptsLabel, shot } from "./linePhrase";
import type { Sample } from "./answer";
import {
  conflictingShots,
  isShooting,
  freeThrowRate,
  noAttemptsLabel,
  shootingRank,
} from "../../lib/shooting";
import { boxCredits } from "../../lib/boxCredits";
import { outcomeLabel } from "./outcome";
import { primaryMeasure } from "../../lib/statLines";
import type { ColumnId, GameResult, ResultRow } from "../../api/search";
import type { StudyResult, StudyRow } from "../../api/study";
import catalog from "../../api/statLines.json";
import {
  amount,
  doubleName,
  basketballNumber,
  ratingText,
  leadingPeer,
  peerLabels,
} from "../../lib/resultDisplay";
import { format } from "../../lib/studyDisplay";
import { unitBasis, type Basis } from "../../lib/quantities";
import { matchupStat } from "../../lib/search";
import type { Column } from "./boardColumns";
import { labels } from "./split";
import { studyHeader, studyMeasures } from "./studyCard";

/** Order and focus are semantic. Density may only shorten the featured line. */
export function featured<T>(
  measures: readonly T[],
  paired: boolean,
  minimal = false,
) {
  const limit = measures.length > 3 && (paired || minimal) ? 2 : 3;
  return measures.slice(0, limit);
}

export type Measure = {
  key: string; // wire column, including "primary" on scalar results
  metric: string;
  basis: Basis;
  label: string;
  unit: string;
  precision: number;
  targets?: import("../../api/study").Test[];
  extreme?: "high" | "low";
  gameMark?: { kind: "high" | "low"; stat: string; short: string };
  denominator?: string;
  perMinutes?: number;
  minuteSource?: { input: string; rate: string; inputs?: string[] };
  // The actual leaves, never the caller-defined formula name.
  expression?: ReadonlySet<string>;
  equivalent?: string;
  rateDigits?: number;
  derived?: boolean;
  combination?: string;
  quotient?: CreditRatio;
  rating?: boolean;
  outcome?: string;
};
/** Formula checks apply to the calculated outputs, not independent
 * box credits alongside them. Each surface uses the same semantic gate. */
export function described(m: Measure) {
  return !m.derived || !!m.quotient || !!m.combination || !!m.expression;
}

/** A bare box credit is ambiguous beside a sample total. */
export function columnHeading(m: Measure) {
  // Retain the full denominator in standalone headings. Hero labels
  // use the compact OT form next to their sample description.
  if (m.basis === "average" && m.label.endsWith(" / " + periodCaption("OT")))
    return m.label.slice(0, -periodCaption("OT").length) + "overtime game";
  return m.extreme
    ? (m.extreme === "high" ? "High " : "Low ") + m.label
    : m.label;
}
export type Reading = {
  raw: number | null;
  text: string;
  uncertain: boolean;
  inputs?: readonly (number | null | undefined)[];
  range?: readonly [number, number];
  missing?: boolean;
  // A verified zero denominator still belongs to the sample. Never treat
  // it as a zero rate or an operand in a comparison.
  intervals?: number;
  trials?: string;
  noAttempts?: ReturnType<typeof noAttemptsLabel>;
};
type Spec<Row> = Measure & { read: (row: Row) => Reading };
const numeric = (v: unknown) =>
  typeof v === "number" && Number.isFinite(v) ? v : null;
export const periodLabel = (metric: string, period: string) =>
  matchupStat(metric) + " / " + periodCaption(period);

// The output belongs to the whole sample clock, never the minutes in
// the visible evidence page. Check the source math at wire precision.
// Multiplying before dividing can change the last few binary digits.
export function minuteBasis(
  row: Sample["row"],
  values: Sample["values"],
  columns: Measure[],
) {
  if (!("keys" in row) || !columns.some((c) => c.perMinutes)) return;
  const clock = numeric(row.values.total_minutes);
  if (!clock || clock <= 0 || row.missing.includes("total_minutes")) return;
  const same = (key: string, want: number) => {
    const value = numeric(row.values[key]);
    return (
      value != null && !row.missing.includes(key) && agreesAtSource(value, want)
    );
  };
  for (const c of columns) {
    if (!c.perMinutes) continue;
    const source = c.minuteSource;
    if (!source) return;
    const total = numeric(row.values[source.input]);
    if (
      total == null ||
      row.missing.includes(source.input) ||
      (source.inputs &&
        (!source.inputs.every(
          (k) => !row.missing.includes(k) && typeof row.values[k] === "number",
        ) ||
          !same(
            source.input,
            source.inputs.reduce((sum, k) => sum + Number(row.values[k]), 0),
          ))) ||
      values[c.key]?.uncertain ||
      !same(source.rate, total / clock) ||
      !same(c.key, (total / clock) * c.perMinutes)
    )
      return;
  }
  // Rounding a fractional clock to a whole minute leaves no loose ".0"
  // beside another player's whole total.
  const minutes = basketballNumber(clock).replace(/\.0$/, "");
  return minutes + (minutes === "1" ? " minute" : " minutes");
}
// The optional context row is visible to projections only. Never add it
// to the operands, ranking, member count or primary drill lookup.
export function displaySample(
  a: import("./answer").Answer | undefined,
  row: StudyRow | ResultRow,
) {
  return a?.companion?.row === row ? a.companion : a?.locate(row);
}

export function reportedCell(
  a: import("./answer").Answer | undefined,
  row: StudyRow | ResultRow,
  key: string,
) {
  const frequency = a?.frequency;
  if (
    frequency?.range &&
    frequency.rateKey === key &&
    displaySample(a, row)?.row === frequency.identity
  )
    return "Possible " + frequency.value;
  const event = a?.reduction?.measures[0];
  if (
    event?.metric === "frequency" &&
    event.basis === "fraction" &&
    key === event.key
  ) {
    const value = displaySample(a, row)?.values[key];
    if (value?.range) return value.text;
  }
  if (a?.ranking && a.outputs?.changes?.bounded) {
    const v = displaySample(a, row)?.values[key];
    if (v?.uncertain && v.range) return "Possible " + v.text;
  }
  const proof = a?.ranking?.partial;
  return proof && "reading" in proof ? proof.reading(row, key) : undefined;
}

// A game count is a count of source observations. An event split can
// pool several credited players (or both teams) in one NBA game.
function pooledCredit(
  q: import("./answer").Scope,
  metric: string,
  basis: Basis,
) {
  if (
    "group_by" in q &&
    (q.metric === metric || (q.calculation === "count" && metric === "games"))
  ) {
    const unit = appearanceUnit(q);
    if (unit) return unit;
  }
  if (
    !(q.basis === "clutch" || q.basis === "shots") ||
    sampleKeys(q).includes(q.subject ?? "player")
  )
    return;
  const unit = q.subject === "team" ? "team game" : "appearance";
  if (metric === "games")
    return q.subject === "team" ? "Team games" : "Appearances";
  if (basis === "average" && metric)
    return matchupStat(metric) + " per " + unit;
}
// Use a formatted label only for this exact verified reading. Incomplete
// evidence and intervals retain their original, more expressive cell.
export function cellText(
  a: import("./answer").Answer | undefined,
  row: StudyRow | ResultRow,
  key: string,
) {
  const s = displaySample(a, row);
  const v = s?.values[key];
  if (v?.trials && !v.uncertain) return v.text;
  if (!s || !v) return;
  if (!s.certain) {
    // A provisional position does not make a verified score less
    // precise. Share its label only when the ranking proof covers this
    // row and column. Uncertain scores still need the complete range.
    if (
      !v.uncertain &&
      v.raw != null &&
      a?.rankingBy?.key === key &&
      row.evidence?.position_complete === false &&
      a.ranking?.partial?.mark(row)
    )
      return v.text;
    return;
  }
  if (v.intervals === 0) return "No interval";
  if (v.noAttempts) return noRateCell(v);
  if (!v.uncertain)
    return a?.observed?.forRow(row)?.readings[key]?.value ?? v.text;
}

// The leaderboard, its supporting table and Share refer to the same
// source pair. A weighted efficiency denominator is never a shot count.
export function shootingProof(
  result: StudyResult | GameResult,
  measures: Measure[],
  locate: (row: Sample["row"]) => Sample | undefined,
) {
  const rank = shootingRank(result);
  if (!rank) return;
  const m = measures.find(
    (x) => x.metric === rank.key && x.basis === "fraction" && !x.derived,
  );
  if (!m) return;
  const unavailable = "Attempts unavailable";
  // Only literal makes and attempts are interchangeable with a compact
  // pair. Keep the original range, volume or weighted denominator otherwise.
  const conflicts = (sample: Sample) => {
    const v = sample.values[m.key];
    return (
      !!v &&
      !v.uncertain &&
      conflictingShots(sample.row, rank.key, v.raw, v.inputs)
    );
  };
  const proof = (row: Sample["row"]) => {
    const sample = locate(row),
      value = sample?.values[m.key];
    if (
      !sample ||
      !value ||
      value.uncertain ||
      !value.inputs?.some((n) => n != null)
    )
      return;
    if (conflicts(sample)) return { pair: undefined };
    if (shot[m.metric]) return { pair: attemptsLabel(sample, m) };
  };
  return {
    ...rank,
    conflicts,
    accuracy(row: Sample["row"], key: string) {
      const check = key === m.key && proof(row);
      return check ? (check.pair ?? unavailable) : undefined;
    },
    inputs(row: Sample["row"]) {
      const check = proof(row);
      return check && !check.pair
        ? { volume: unavailable, basis: unavailable }
        : rank.inputs(row);
    },
    detail(row: Sample["row"]) {
      const check = proof(row);
      return check ? (check.pair ?? unavailable) : rank.inputs(row).volume;
    },
  };
}

// Zero field-goal attempts can coexist with made or attempted free throws.
// A verified nonzero numerator over zero is possible only for FTA/FGA.
export function noRateCell(v: Reading) {
  return v.noAttempts && v.inputs?.[0]
    ? amount(v.inputs[0]) + " FTA · " + v.noAttempts
    : v.noAttempts;
}

function reading(
  row: StudyRow | ResultRow,
  key: string,
  metric: string,
  raw: number | null,
  text: string,
  inputs?: Reading["inputs"],
  sourceKey = key,
): Reading {
  const e = row.evidence;
  const ids = Array.from(
    new Set([key, sourceKey, ...(key === "primary" ? [metric] : [])]),
  );
  const missing = ids.some(
    (k) =>
      row.missing?.some((m) => m === k) ||
      (e && "missing" in e && e.missing?.includes(k)),
  );
  const incomplete =
    missing ||
    ids.some(
      (k) =>
        e?.uncertain_measures?.includes(k) ||
        e?.value_ranges?.[k] ||
        e?.rate_ranges?.[k]?.some(Boolean),
    );
  // Bind the interval to the requested quantity, not whichever entry in
  // uncertain_measures happens to come first.
  const limits = e?.value_ranges?.[sourceKey];
  const range =
    limits &&
    limits.length === 2 &&
    limits.every(Number.isFinite) &&
    limits[0] <= limits[1] &&
    e?.uncertain_measures?.includes(sourceKey)
      ? (limits as [number, number])
      : undefined;
  const noAttempts =
    !incomplete &&
    raw == null &&
    ["fg_pct", "ft_pct", "fg3_pct", "efg_pct", "ts_pct", "fta_rate"].includes(
      metric,
    ) &&
    (key === "primary" && "sample" in row
      ? row.value === null ||
        (Array.isArray(row.value) &&
          row.sample.average === null &&
          row.sample.denominator === 0)
      : row.values?.[key as ColumnId] === null) &&
    inputs?.length === 2 &&
    inputs[1] === 0 &&
    (metric === "fta_rate" ? !!freeThrowRate(inputs, raw) : inputs[0] === 0) &&
    isShooting(metric) &&
    !conflictingShots(row, metric, raw, inputs);
  return {
    raw,
    text,
    uncertain: incomplete || raw == null,
    inputs,
    range,
    missing,
    noAttempts: noAttempts ? noAttemptsLabel(metric) : undefined,
  };
}

export function gameMeasures(
  r: GameResult,
  columns: Column[],
  count: ReturnType<typeof counter>,
): Spec<ResultRow>[] {
  const q = r.request;
  // A multi-player game list embeds a bounded preview of each list.
  // Count the original qualifying performances, never the embedded slice.
  if (
    q.calculation === "games" &&
    r.group_count > 1 &&
    !q.analysis &&
    columns[0]?.basis === "count"
  )
    return [
      {
        key: "primary",
        metric: "games",
        basis: "count",
        unit: "games",
        label: "Games",
        precision: 0,
        read: (row) =>
          reading(
            row,
            "primary",
            "games",
            numeric(row.sample.performances),
            amount(row.sample.performances),
          ),
      },
    ];
  return columns.map((c) => {
    const { key } = c;
    const rating =
      key === "primary" &&
      (q.calculation === "average" ||
        q.calculation === "rate" ||
        (q.calculation === "games" && c.basis === "value")) &&
      gameContext(q.metric)?.rating;
    const tally = key === "primary" ? count : undefined;
    const basis = tally ? "count" : rating ? "ratio" : c.basis;
    const stat = catalog[key as ColumnId];
    const sourceKey = key === "primary" ? primaryMeasure(r) : key;
    const metric =
      q.sequence === "run_count" && key === "primary"
        ? "streaks"
        : key === "games" ||
            (key === "primary" &&
              basis === "count" &&
              q.calculation === "count")
          ? "games"
          : c.metric;
    const keyName =
      key === "primary"
        ? q.calculation === "rate" || q.calculation === "average"
          ? metric
          : q.calculation
        : key;
    const outcome = outcomeLabel(keyName, q.period) ? keyName : undefined;
    const label =
      outcomeLabel(keyName, q.period) ??
      scoreFieldLabel(metric, basis, q.period) ??
      contextLabel(metric, basis, q.period) ??
      (metric === "streaks"
        ? "Streaks"
        : q.period && basis === "average"
          ? periodLabel(metric, q.period)
          : metric === "games"
            ? "Games"
            : basis === "total" &&
                !["double_double", "triple_double"].includes(metric)
              ? "Total " + matchupStat(metric)
              : c.title);
    return {
      key,
      metric: tally?.key ?? outcome ?? metric,
      rating,
      rateDigits: rating ? 2 : undefined,
      extreme:
        key === "primary" &&
        (q.calculation === "high" || q.calculation === "low")
          ? q.calculation
          : undefined,
      outcome,
      label: tally?.label ?? pooledCredit(q, metric, basis) ?? label,
      basis,
      unit: stat?.unit ?? (basis === "fraction" ? "fraction" : r.unit),
      precision: stat?.precision ?? (basis === "count" ? 0 : 2),
      denominator:
        stat?.denominator ??
        (basis === "fraction"
          ? (catalog[sourceKey as ColumnId]?.denominator ?? undefined)
          : basis === "average"
            ? "games"
            : undefined),
      read: (row) => {
        const resolved =
          key === "primary" && r.drill != null && Array.isArray(row.value)
            ? row.answer_value
            : c.get(row);
        const inputs = stat
          ? row.rate_inputs?.[key as ColumnId]
          : basis === "record"
            ? [row.sample.wins, row.sample.team_games]
            : (basis === "fraction" || basis === "percent") &&
                !(Array.isArray(row.value) && resolved === undefined)
              ? doubleName(metric)
                ? [row.sample.total, row.sample.performances]
                : [row.sample.numerator, row.sample.denominator]
              : undefined;
        return reading(
          row,
          key,
          metric,
          numeric(resolved),
          basis === "count"
            ? c.show(row)
            : creditText(metric, numeric(resolved), c.show(row)),
          inputs,
          sourceKey,
        );
      },
    };
  });
}

export function studyMetrics(
  r: StudyResult,
  outputs = studyMeasures(r),
): Spec<StudyRow>[] {
  if (outputs.changes) return outputs.changes.measures;
  const { projection } = outputs;
  const s =
    projection?.source ??
    r.request.stages.find((stage) => stage.name === r.view);
  const compute = projection?.compute ?? s?.compute;
  if (!s) return [];
  const keys = [...outputs.keys];
  if (
    !keys.length &&
    s.kind === "games" &&
    s.measures?.includes("games") &&
    r.columns.games
  )
    keys.push("games");
  return keys.map((key) => {
    const { unit, precision, denominator } = r.columns[key];
    const club =
      outputs.series?.stage.kind === "summary" &&
      outputs.series.columns.get(key);
    if (club) {
      const value = seriesReading(r, club);
      return {
        ...club,
        precision,
        derived: true,
        read: (row) => {
          const v = value(row);
          const read = reading(
            row,
            key,
            club.metric,
            numeric(row.values[key]),
            v?.text ?? "Unverified",
            v?.inputs,
          );
          return v ? read : { ...read, raw: null, uncertain: true };
        },
      };
    }
    const rating =
      s.kind === "ratings" &&
      s.measures.includes(key) &&
      gameContext(key)?.rating &&
      unit === (key === "pace" ? "possessions/48" : "PTS/100");
    const stat =
      s.kind === "games" && s.measures?.includes(key)
        ? catalog[key as ColumnId]
        : undefined;
    const period = s.kind === "games" ? s.period : undefined;
    const score =
      s.kind === "games" ? studyGameField(s, key, r.columns) : undefined;
    const outcome =
      s.kind === "games" &&
      s.measures.includes(key) &&
      outcomeLabel(key, period)
        ? key
        : undefined;
    const credits = !stat ? boxCredits(s, key, compute) : undefined;
    const verified = credits?.unit === unit ? credits : undefined;
    const quotient = creditRatio(s, key, r.columns, compute);
    const nativeBasis = rating
      ? "ratio"
      : (score?.basis ??
        verified?.basis ??
        (outcome && outcome !== "win_pct"
          ? "count"
          : stat?.calculation === "total"
            ? "total"
            : stat?.calculation === "average"
              ? "average"
              : unitBasis(unit)));
    const targets =
      unit === "tests" && r.columns[key].dimension === "tests"
        ? compute?.find((f) => f.id === key && f.op === "count_if")?.tests
        : undefined;
    const formula = compute?.find((c) => c.id === key && c.op === "product");
    const perMinute = compute?.find(
      (c) =>
        (c.op === "per_minute" || c.op === "ratio") &&
        c.args?.length === 2 &&
        c.args[1] === "total_minutes" &&
        (c.id === key ||
          (formula?.args?.length === 2 && formula.args.includes(c.id))),
    );
    const unscaled = perMinute?.id === key;
    const scale = unscaled
      ? 1
      : formula?.args?.find((x) => typeof x === "number");
    const field = perMinute?.args?.[0];
    const input =
      s.kind === "games" &&
      typeof field === "string" &&
      s.measures?.includes(field) &&
      s.measures.includes("total_minutes")
        ? catalog[field as ColumnId]
        : undefined;
    const sum =
      typeof field === "string" &&
      !input &&
      s.kind === "games" &&
      s.measures.includes("total_minutes")
        ? boxCredits(s, field, compute)
        : undefined;
    const combined =
      sum?.basis === "total" &&
      typeof field === "string" &&
      r.columns[field]?.unit === sum.unit
        ? sum
        : undefined;
    const rateUnit =
      input?.calculation === "total" ? input.unit : combined?.unit;
    const perMinutes =
      scale &&
      scale > 0 &&
      Number.isFinite(scale) &&
      rateUnit &&
      (!denominator || denominator === "total_minutes") &&
      unit === rateUnit + (unscaled ? "/min" : "/" + scale + " min")
        ? scale
        : undefined;
    const term =
      !quotient && !perMinutes
        ? calculatedField(s, key, r.columns, compute)
        : undefined;
    const aggregate = outputs.summary?.field(key);
    const record = outputs.summary?.record;
    const winRate = record?.key === key ? record : undefined;
    const basis =
      aggregate?.source.op === "count"
        ? "count"
        : winRate
          ? "fraction"
          : targets?.length
            ? "count"
            : perMinutes
              ? "average"
              : quotient && !quotient.share
                ? "ratio"
                : nativeBasis;
    // Per-minute rates are often smaller than one tenth. Preserve the
    // supplied precision in the values, scale and gap alike. The median
    // of whole box credits can include a half, even when both ends are whole.
    const rateDigits =
      (term && basis === "ratio") || (quotient && !quotient.share)
        ? 2
        : perMinutes === 1 || basis === "deviation"
          ? precision
          : basis === "median"
            ? 1
            : undefined;
    // Formula IDs are local identifiers. Only a catalog measure, or a
    // checked transform of one, establishes a native box credit.
    const games = key === "games" && !!outputs.games;
    const derived = !games && !score && !stat && !outcome && !perMinutes;
    const combination =
      verified?.name ?? (perMinutes ? combined?.name : undefined);
    const metric = rating
      ? key
      : (score?.metric ??
        outcome ??
        (games
          ? "games"
          : (stat?.metric ?? (perMinutes && input ? input.metric : ""))));
    const label =
      (rating ? gameContext(key)?.title : undefined) ??
      quotient?.label ??
      term?.caption ??
      score?.label ??
      (outcome && outcomeLabel(outcome, period)) ??
      (perMinutes || combination
        ? unit
        : stat && period && basis === "average"
          ? periodLabel(metric, period)
          : metric === "games"
            ? "Games"
            : stat && basis === "average" && labels[metric]
              ? labels[metric]
              : stat && basis === "total"
                ? "Total " + matchupStat(metric)
                : stat && basis === "fraction"
                  ? stat.label
                  : studyHeader(r, key, true, outputs).label);
    const peers =
      // Unranked moving samples describe a sequence. An adjacent
      // date (or page boundary) must not change a running average's
      // displayed precision. Ranked observations still resolve ties.
      s.kind === "games" &&
      (openField(s, true) ||
        (!s.rank &&
          (s.window?.mode === "running" || s.window?.mode === "rolling")))
        ? []
        : r.rows.filter(
            (x) => !x.context?.subtotal && (!s.rank || leadingPeer(x, key)),
          );
    const within = s.rank?.within;
    const extra = peerLabels(
      ((basis === "average" && !rateDigits) || basis === "fraction") &&
        (!s.rank || key === s.rank.column)
        ? peers
        : [],
      (x) => numeric(x.values[key]),
      basis === "fraction",
      within?.length ? (row) => within.map((k) => row.keys[k]) : undefined,
    );
    return {
      key,
      metric,
      outcome,
      basis,
      targets,
      expression: term?.metrics,
      equivalent: term?.duplicate,
      label: (s.kind === "games" && pooledCredit(s, metric, basis)) || label,
      unit,
      precision,
      denominator,
      perMinutes,
      minuteSource:
        perMinutes && perMinute && typeof field === "string"
          ? { input: field, rate: perMinute.id, inputs: combined?.inputs }
          : undefined,
      rateDigits: rating ? 2 : rateDigits,
      rating,
      derived: derived && !rating,
      combination,
      quotient,
      read: (row) => {
        const v = row.values[key];
        const raw = numeric(v);
        const text =
          (winRate?.verified(row) &&
            raw != null &&
            basketballNumber(raw, true)) ||
          (aggregate?.source.op === "mean" &&
            raw != null &&
            basketballNumber(raw, basis === "fraction")) ||
          (rating && raw != null && ratingText(key, raw)) ||
          (raw != null && extra?.(row, raw)) ||
          (dateCredit(metric) && raw != null
            ? basketballNumber(raw)
            : format(
                v ?? null,
                unit,
                (quotient && !quotient.share) || (term && basis === "ratio")
                  ? 2
                  : precision,
              ));
        const v0 = reading(
          row,
          key,
          metric,
          raw,
          // The spread of a signed credit has no direction of its own.
          basis === "deviation" ? text : creditText(metric, raw, text),
          row.rate_inputs?.[key],
        );
        if (term && term.read(row) == null) return { ...v0, uncertain: true };
        if (winRate && !winRate.verified(row))
          return { ...v0, uncertain: true };
        if (quotient) {
          const inputs = ratioInputs(row, quotient);
          return { ...v0, inputs, uncertain: v0.uncertain || !inputs };
        }
        if (distribution(basis) && raw != null) {
          if (
            (raw < 0 && (basis === "deviation" || metric !== "plus_minus")) ||
            (basis === "median" && !Number.isSafeInteger(raw * 2))
          )
            return { ...v0, uncertain: true };
          if (basis === "median")
            return { ...v0, text: creditText(metric, raw, amount(raw)) };
        }
        if (metric !== "gap") return v0;
        const intervals = gapIntervals(row);
        if (intervals == null) return { ...v0, uncertain: true };
        return { ...v0, intervals };
      },
    };
  });
}
