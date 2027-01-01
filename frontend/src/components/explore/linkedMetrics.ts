import { periodDenominator } from "../../api/metricTerms";
import { creditRatio, ratioEvidence, ratioInputs } from "../../lib/creditRatio";
import { terminalFields } from "../../lib/studies";
import { scoreFieldLabel, studyScoreField } from "../../lib/scoreField";
import { freeThrowRate } from "../../lib/shooting";
import type {
  Formula,
  GameStage,
  MatchStage,
  StudyResult,
  StudyRow,
} from "../../api/study";
import type { ColumnId } from "../../api/search";
import catalog from "../../api/statLines.json";
import { shotCounts, amount, distinctLabels } from "../../lib/resultDisplay";
import { matchupStat } from "../../lib/search";
import {
  displayGap,
  scaleValue,
  verifiedChange,
  outcomeLabel,
  recordLine,
} from "../../lib/quantities";
import { linkedScope } from "./linkedScope";
import { shot, verifiedShots } from "./linePhrase";
import { labels } from "./split";
// A weighted denominator is never an attempt count. A group may
// contain enough information to explain the basis without each shot.
export function linkedVolume(
  key: string,
  inputs: (number | null)[] | undefined,
  value: number,
  games: number,
) {
  if (!inputs) return;
  if (shot[key])
    return verifiedShots(inputs, value)
      ? shotCounts(key, amount(inputs[0]), amount(inputs[1]))
      : undefined;
  const [n, d] = inputs;
  if (
    n == null ||
    d == null ||
    n < 0 ||
    !(d > 0) ||
    !Number.isFinite(d) ||
    Math.abs(n / d - value) > 1e-12
  )
    return;
  if (
    key === "efg_pct" &&
    n <= 1.5 * d &&
    Number.isSafeInteger(n * 2) &&
    Number.isSafeInteger(d)
  )
    return amount(d) + " FGA";
  if (!Number.isSafeInteger(n)) return;
  if (key === "ts_pct") return amount(n) + " PTS";
  if (key === "fta_rate") return freeThrowRate(inputs, value);
  if (key === "win_pct" && n <= d && d === games)
    return amount(n) + "–" + amount(d - n) + " W–L";
}

// Resolve every operand against its named source. Compare quarters with
// quarters and halves with halves, never a period with full-game credits.
function interval(
  r: StudyResult,
  name: string,
  row: StudyRow,
  bounded = false,
) {
  const nKey = name + ".games",
    span =
      bounded && row.values[nKey] === null
        ? row.evidence.value_ranges[nKey]
        : undefined,
    games = span ? span[0] : row.values[nKey],
    first = row.values[name + ".first_date"],
    last = row.values[name + ".last_date"];
  if (
    r.columns[nKey]?.unit !== "games" ||
    typeof games !== "number" ||
    !Number.isSafeInteger(games) ||
    games < 1 ||
    (span &&
      (span.length !== 2 ||
        typeof span[1] !== "number" ||
        !Number.isSafeInteger(span[1]) ||
        span[1] <= games)) ||
    typeof first !== "string" ||
    typeof last !== "string" ||
    first > last ||
    ![first, last].every(
      (day) =>
        /^\d{4}-\d{2}-\d{2}$/.test(day) && Number.isFinite(Date.parse(day)),
    )
  )
    return;
  return { games, first, last, row, span };
}
// Only final outcomes share the game's denominator. A won quarter
// is not a team win. Never pair a count with an unrelated sample.
function sourceRecord(
  stage: GameStage,
  sample: NonNullable<ReturnType<typeof interval>>,
) {
  const { games, row } = sample;
  const read = (key: string) => row.values[stage.name + "." + key];
  const w = read("wins"),
    l = read("losses");
  const hasW = stage.measures.includes("wins");
  const hasL = stage.measures.includes("losses");
  if ((hasW && typeof w !== "number") || (hasL && typeof l !== "number"))
    return;
  const wins = hasW ? Number(w) : games - Number(l);
  const record = recordLine(games, wins, hasL ? Number(l) : games - wins);
  if (
    !record ||
    (stage.measures.includes("win_pct") && record.rate !== read("win_pct")) ||
    stage.steps?.some(
      (step) =>
        "wl" in step && (step.wl === "W" ? record.losses : record.wins) !== 0,
    )
  )
    return;
  return record;
}
function linkedSource(
  r: StudyResult,
  match: MatchStage,
  name: string,
  partial: boolean,
  member?: StudyRow | "empty",
) {
  const row = member === "empty" ? undefined : (member ?? r.rows[0]);
  if (member === "empty" && (r.rows.length || r.group_count || !match.rank))
    return;
  const s = r.request.stages.find((s) => s.name === name);
  const m = r.stages.find((m) => m.name === name);
  if (s?.kind !== "games" || m?.kind !== "games" || m.period !== s.period)
    return;
  if (partial && (s.window || s.minimums?.length || s.having?.length)) return;
  const sample = row && !partial ? interval(r, name, row, !!member) : undefined;
  if (row && !partial && !sample) return;
  // Only a guaranteed lower bound can qualify a bounded sample. Never
  // treat it as an exact GP, window length, or record denominator.
  if (
    sample?.span &&
    (s.window ||
      s.steps?.some((t) => "last" in t) ||
      s.measures.some((k) => ["wins", "losses", "win_pct"].includes(k)))
  )
    return;
  const counts = s.measures.some((k) => k === "wins" || k === "losses");
  const record = counts && sample ? sourceRecord(s, sample) : undefined;
  if (counts && (partial || (sample && !record))) return;
  const id =
    member === "empty" ? undefined : member?.keys[s.subject ?? "player"];
  if (member && member !== "empty" && (!id || typeof id !== "number")) return;
  const tests = member
    ? (match.having ?? []).flatMap((t) =>
        typeof t.value === "number" && t.column.startsWith(name + ".")
          ? [{ ...t, column: t.column.slice(name.length + 1) }]
          : [],
      )
    : [];
  const scope = linkedScope(
    s,
    sample,
    member
      ? { id: typeof id === "number" ? id : undefined, tests, axes: match.on }
      : undefined,
  );
  if (
    !scope ||
    m.keys.join() !== match.on.join() ||
    (!member && match.on.join() !== scope.side) ||
    (row && row.keys[scope.side] !== scope.id)
  )
    return;
  const unmatched = r.unmatched?.[name];
  if (
    !row &&
    member !== "empty" &&
    (!unmatched ||
      m.groups !== unmatched.length ||
      m.groups > 1 ||
      (m.groups === 1 && unmatched[0].keys[scope.side] !== scope.id))
  )
    return;
  return { scope, stage: s, sample, record, unmatched: unmatched?.[0] };
}
type Source = NonNullable<ReturnType<typeof linkedSource>>;
export function operand(
  r: StudyResult,
  sources: Map<string, Source>,
  ref: string | number,
  formulas?: Formula[],
) {
  if (typeof ref !== "string") return;
  // Match formulas operate on qualified column references. Resolve
  // both credits in one games stage before comparing two quotients.
  if (formulas && !ref.includes(".")) {
    for (const [name, source] of sources) {
      const prefix = name + ".";
      const ratio = creditRatio(source.stage, ref, r.columns, formulas, prefix);
      if (!ratio) continue;
      const keys = [ratio.top.key, ratio.bottom.key].map((k) =>
        k.slice(prefix.length),
      );
      return {
        ...source,
        ref,
        ratio,
        key: [ratio.share ? "share" : "ratio", ...keys].join(":"),
        stat: { metric: ratio.share ? "scoring_share" : "ratio" },
        basis: ratio.share ? ("fraction" as const) : ("ratio" as const),
        sourceUnit: r.columns[ref].unit,
        unit: ratio.label,
      };
    }
    return;
  }
  const [name, key, ...rest] = ref.split(".");
  const source = sources.get(name);
  if (!key || rest.length || !source || !source.stage.measures.includes(key))
    return;
  const { stage: s } = source;
  // Score columns belong to a side. A plain PTS unit alone cannot
  // tell us whether they describe the team or its opponent.
  const col = r.columns[ref];
  const score = col && studyScoreField(s, key, col);
  if (score)
    return {
      ...source,
      key,
      stat: { metric: score.metric },
      ref,
      basis: score.basis,
      sourceUnit: col.unit,
      // The operand carries the specific period in its sample label.
      // A shared unit must apply to both operands, including the base.
      unit: scoreFieldLabel(
        score.metric,
        score.basis,
        periodDenominator(s.period) === "half"
          ? "halves"
          : periodDenominator(s.period) === "Q"
            ? "quarters"
            : s.period,
      )!,
    };
  const stat = catalog[key as ColumnId];
  if (key === "wins" || key === "losses") {
    if (col?.unit !== stat.unit || col.denominator != null) return;
    return {
      ...source,
      key,
      stat: { metric: key },
      ref,
      basis: "count" as const,
      sourceUnit: stat.unit,
      unit: outcomeLabel(key, s.period)!,
    };
  }
  if (!stat || !["average", "total", "rate"].includes(stat.calculation)) return;
  const unit =
    s.period && stat.calculation === "average"
      ? stat.unit.replace(/\/G$/, "/" + periodDenominator(s.period))
      : stat.unit;
  const sourceUnit = col?.unit;
  if (
    sourceUnit !== unit &&
    !(s.period === "OT" && sourceUnit === unit.replace(/\/OT game$/, "/OT"))
  )
    return;
  const basis =
    stat.unit === "fraction"
      ? ("fraction" as const)
      : stat.calculation === "total"
        ? ("total" as const)
        : ("average" as const);
  return {
    ...source,
    key,
    stat,
    ref,
    basis,
    sourceUnit,
    unit:
      basis === "fraction"
        ? stat.label
        : basis === "total"
          ? "Total " + matchupStat(stat.metric)
          : s.period
            ? unit.replace("/", " / ")
            : labels[stat.metric] || stat.unit,
  };
}

function comparison(
  r: StudyResult,
  sources: Map<string, Source>,
  formula: Formula,
  formulas: Formula[],
) {
  const { op, args, id } = formula;
  if ((op !== "change" && op !== "difference") || args?.length !== 2) return;
  const now = operand(r, sources, args[0], formulas),
    base = operand(r, sources, args[1], formulas);
  if (
    !now ||
    !base ||
    now.stage.name === base.stage.name ||
    now.key !== base.key ||
    now.scope.id !== base.scope.id ||
    now.scope.side !== base.scope.side ||
    now.sourceUnit !== base.sourceUnit ||
    periodDenominator(now.stage.period) !== periodDenominator(base.stage.period)
  )
    return;
  const relative = op === "change",
    rate = now.basis === "fraction";
  const unit = now.unit;
  const deltaLabel = relative
    ? "relative change"
    : rate
      ? "percentage points"
      : unit;
  const expectedUnit = relative || rate ? deltaLabel : now.sourceUnit;
  const col = r.columns[id];
  if (
    col?.unit !== expectedUnit ||
    (relative && col.denominator != null && col.denominator !== base.ref)
  )
    return;
  return { id, now, base, relative, rate, unit, deltaLabel, key: now.key };
}

// Other supported credits (including attempts and minutes) cannot
// legitimately have a negative baseline.
const signedMetric: Readonly<Record<string, string>> = {
  plus_minus: "Plus/minus",
  margin: "Scoring margin",
  final_margin: "Final margin",
  rest_advantage: "Rest advantage",
};
export function exactOperand(def: NonNullable<ReturnType<typeof operand>>) {
  const { sample, stat, ref, basis, ...source } = def;
  if (!sample) return;
  const { row, games, first, last } = sample;
  const raw = row.values[ref],
    e = row.evidence;
  if (
    typeof raw !== "number" ||
    !Number.isFinite(raw) ||
    (raw < 0 && !signedMetric[stat.metric]) ||
    e.value_ranges[ref] ||
    e.rate_ranges?.[ref]?.some(Boolean)
  )
    return;
  const ratio = "ratio" in def ? def.ratio : undefined;
  const totals = ratio && ratioInputs(row, ratio);
  if (ratio && !totals) return;
  const inputs = totals ? [...totals] : row.rate_inputs?.[ref],
    detail =
      ratio && totals
        ? ratioEvidence(ratio, ...totals, true)
        : linkedVolume(stat.metric, inputs, raw, games);
  if (basis === "fraction" && !detail) return;
  return {
    ...source,
    stat,
    ref,
    basis,
    games,
    first,
    last,
    inputs,
    detail,
    raw,
    value: scaleValue(raw, basis, basis === "ratio" ? 2 : undefined),
  };
}
export function linkedValue(
  def: NonNullable<ReturnType<typeof comparison>>,
  row: StudyRow,
) {
  const { id, relative, rate, unit, deltaLabel } = def;
  const now = exactOperand(def.now),
    base = exactOperand(def.base);
  const d = row.values[id];
  if (
    !now ||
    !base ||
    def.now.sample?.span ||
    def.base.sample?.span ||
    row.evidence.value_ranges[id]
  )
    return;
  // Each value lives in a different column. Compare the two labels
  // together, before checking whether the displayed subtraction agrees.
  if (
    now.value === base.value &&
    now.raw !== base.raw &&
    (rate || now.basis === "average" || now.basis === "ratio")
  ) {
    const labels = distinctLabels([now.raw, base.raw], rate);
    now.value = labels.get(now.raw) ?? now.value;
    base.value = labels.get(base.raw) ?? base.value;
  }
  const common = {
    id,
    key: now.key,
    now,
    base,
    relative,
    unit,
    deltaLabel,
    rate,
  };
  // A known zero denominator makes the requested relative result
  // undefined. This is not a missing operand or permission to invent a tie.
  if (relative && base.raw === 0 && d === null)
    return {
      ...common,
      gap: undefined,
      cell: "N/A",
      value: "N/A",
      change: unit + " relative change unavailable",
      direction: undefined,
      explanation:
        (signedMetric[now.stat.metric] ?? unit) +
        " has a zero baseline. Percentage change can’t be calculated.",
    };
  const signedBase = relative && base.raw < 0;
  if (
    typeof d !== "number" ||
    !verifiedChange(
      now.raw,
      base.raw,
      d,
      signedBase
        ? "signedRelative"
        : relative
          ? "relative"
          : rate
            ? "points"
            : "absolute",
    )
  )
    return;
  const gap = displayGap(
    relative ? "relative" : rate ? "points" : now.basis,
    d,
    unit,
    relative ? undefined : now.value,
    relative ? undefined : base.value,
    undefined,
    [now.raw, base.raw],
  );
  const value = d === 0 ? "Tie" : gap.signed + (relative ? "%" : "");
  const change = d === 0 ? unit + " tied" : value + " " + deltaLabel;
  return {
    ...common,
    cell: value + (rate && !relative && gap.delta ? " percentage points" : ""),
    gap,
    value,
    change,
    direction:
      signedBase && d
        ? signedMetric[now.stat.metric] +
          (now.raw > base.raw ? " was higher." : " was lower.")
        : undefined,
    explanation:
      signedBase && d
        ? "Dividing by a negative baseline reverses the sign."
        : undefined,
  };
}

// Several differences share a two-sided layout only when their reference
// direction agrees and the comparison covers every requested source key.
// The formula also defines the requested comparison when one or both
// populations fail to qualify. Only linkedValue can assert a result.
export function linkedMetrics(
  r: StudyResult,
  match: MatchStage,
  partial = false,
  member?: StudyRow | "empty",
) {
  if (!match.compute?.length) return;
  const sources = new Map<string, Source>();
  for (const key of [match.left, match.right]) {
    const source = linkedSource(r, match, key, partial, member);
    if (!source) return;
    sources.set(key, source);
  }
  const formulas = match.compute;
  const terminals = new Set(terminalFields([], formulas));
  if (
    !terminals.size ||
    new Set(formulas.map((f) => f.id)).size !== formulas.length
  )
    return;
  const fields = formulas
    .filter((f) => terminals.has(f.id))
    .map((f) => comparison(r, sources, f, formulas));
  if (!fields.every((x): x is NonNullable<typeof x> => !!x)) return;
  const first = fields[0];
  // A two-row projection is lossless only if the sides include every
  // requested measure. The full ranked grid keeps supplemental columns.
  const covered = (key: "now" | "base") => {
    const used = new Set(
      fields.flatMap((f) => {
        const x = f[key];
        return "ratio" in x && x.ratio
          ? [x.ratio.top.key, x.ratio.bottom.key]
          : [x.ref];
      }),
    );
    const s = first[key].stage;
    return s.measures.every((k) => used.has(s.name + "." + k));
  };
  if (
    new Set(fields.map((f) => f.id)).size !== fields.length ||
    new Set(fields.map((f) => f.key)).size !== fields.length ||
    (!member && (!covered("now") || !covered("base"))) ||
    (partial && fields.some((f) => "ratio" in f.now)) ||
    fields.some(
      (f) =>
        f.now.stage !== first.now.stage ||
        f.base.stage !== first.base.stage ||
        f.relative !== first.relative,
    )
  )
    return;
  return fields;
}
