import {
  recordLine,
  finalResult,
  periodResult,
  outcomeLabel,
} from "../../lib/quantities";
import type { PeriodScope } from "../../api/study";
import type { Facts, Sample, Scope } from "./answer";
import type { Measure, Reading } from "./answerMeasures";

export { periodResult, finalResult, outcomeLabel } from "../../lib/quantities";
// A rate split by the very outcome being measured is fixed by that
// definition. A perfect record in a venue or time range is not.
export function determinedByResult(a: Facts, m: Measure) {
  return (
    !a.period &&
    a.by.includes("outcome") &&
    !!m.outcome &&
    a.rows.length > 0 &&
    a.rows.every((x) => {
      const w = x.groups.outcome === "W";
      if (!w && x.groups.outcome !== "L") return false;
      const expected =
        m.outcome === "win_pct"
          ? Number(w)
          : m.outcome === "wins"
            ? w
              ? x.games
              : 0
            : m.outcome === "losses"
              ? w
                ? 0
                : x.games
              : undefined;
      const v = x.values[m.key];
      return (
        x.certain &&
        !!x.games &&
        expected != null &&
        !!v &&
        !v.uncertain &&
        v.raw === expected
      );
    })
  );
}

export function rateBasis(a: Facts) {
  const rate = a.measures[0];
  if (rate?.outcome !== "win_pct" || !determinedByResult(a, rate)) return;
  const sides = new Set(a.rows.map((x) => x.groups.outcome));
  if (sides.size > 1)
    return "Splitting by result fixes win rates at 100% or 0%";
  return sides.has("W")
    ? "Wins alone always give a 100% win rate"
    : "Losses alone always give a 0% win rate";
}

export function finalCount(c: Measure) {
  return (
    c.basis === "count" && (c.outcome === "wins" || c.outcome === "losses")
  );
}

// Only counts of these appearances can be compared or described as
// a result out of GP. The games protocol also supplies the final record.
export function countMatches(x: Sample, c: Measure) {
  const v = x.values[c.key]?.raw,
    n = x.games;
  if (n == null || v == null || !Number.isSafeInteger(v) || v < 0 || v > n)
    return false;
  if (c.metric === "games") return v === n;
  if (!("sample" in x.row) || (c.metric !== "wins" && c.metric !== "losses"))
    return true;
  const { wins, losses } = x.row.sample;
  return (
    wins != null &&
    losses != null &&
    wins + losses === n &&
    v === (c.metric === "wins" ? wins : losses)
  );
}
export function finalRecord(keys: readonly string[]) {
  return keys.length === 2 && keys.includes("wins") && keys.includes("losses");
}
// Final wins and losses form a record, even if an unrelated measure
// falls between them. Keep both source columns and their order in files.
export function recordPair<T extends { key: string }>(columns: T[]) {
  const parts = columns.filter((c) => c.key === "wins" || c.key === "losses");
  if (!finalRecord(parts.map((c) => c.key))) return;
  return {
    first: parts[0],
    other: parts[1],
    together: columns.filter((c) => c !== parts[1]),
  };
}
// A mixed line may name wins and losses separately and may also
// request the percentage. Never merge counts with a different basis.
export function matchingRecord(
  x: Sample,
  pair: { first: Measure; other: Measure },
  rate?: Measure,
  known = x.record,
) {
  const sides = [pair.first, pair.other];
  if (
    !x.certain ||
    sides.some(
      (c) => !finalCount(c) || !countMatches(x, c) || x.values[c.key].uncertain,
    )
  )
    return;
  const record =
    known ?? recordLine(x.games, x.values.wins?.raw, x.values.losses?.raw);
  if (
    !record ||
    record.wins !== x.values.wins?.raw ||
    record.losses !== x.values.losses?.raw
  )
    return;
  if (rate) {
    const value = x.values[rate.key];
    if (
      value?.uncertain ||
      value?.raw !== record.rate ||
      value.inputs?.[0] !== record.wins ||
      value.inputs[1] !== x.games
    )
      return;
  }
  return record;
}
// One format supplies a win fraction with a record. The other supplies
// the two counts separately. Keep the source cells available for sorting.
function finalLine(x: Sample, measures: Measure[]) {
  if (!x.certain || measures.some((c) => x.values[c.key]?.uncertain)) return;
  const row = x.row;
  if ("sample" in row) {
    const { wins, losses } = row.sample;
    const line = recordLine(x.games, wins, losses);
    if (!line || line.rate !== x.values[measures[0].key].raw) return;
    return line;
  }
  return recordLine(x.games, x.values.wins?.raw, x.values.losses?.raw);
}
// The original columns remain sortable and exportable. Only the
// presentation of an exact two-count record is joined. This operates
// on our own readings, never on a server row or a formula output.
export function recordMeasures(
  q: Scope | undefined,
  rows: Sample[],
  requested: Measure[],
  compare: boolean,
) {
  // A standings table can ask for winning percentage and both final
  // counts. Verify one W–L for the card, retaining all three source cells.
  if (q?.rank && requested[0]?.outcome === "win_pct") {
    const sides = requested.filter(finalCount);
    const pair = finalRecord(sides.map((c) => c.key));
    const valid = rows.every((x) => {
      const rate = x.values[requested[0].key],
        n = x.games;
      const [wins, total] = rate.inputs ?? [];
      if (
        !n ||
        !Number.isSafeInteger(n) ||
        wins == null ||
        !Number.isSafeInteger(wins) ||
        wins < 0 ||
        wins > n ||
        total !== n ||
        rate.raw !== wins / n ||
        rate.uncertain ||
        ("sample" in x.row &&
          (x.row.sample.wins !== wins || x.row.sample.losses !== n - wins)) ||
        sides.some(
          (c) =>
            x.values[c.key].uncertain ||
            x.values[c.key].raw !== (c.outcome === "wins" ? wins : n - wins),
        )
      )
        return false;
      if (pair && x.certain)
        x.record = recordLine(n, wins, x.values.losses.raw);
      return !pair || !!x.record;
    });
    return { measures: requested, valid };
  }
  const counts =
    q &&
    "kind" in q &&
    !q.compute?.length &&
    finalRecord(q.measures) &&
    requested.every((c) => c.outcome) &&
    finalRecord(requested.map((c) => c.key));
  if (!counts && !(requested.length === 1 && requested[0].basis === "record"))
    return { measures: requested, valid: true };
  for (const x of rows) x.record = finalLine(x, requested);
  const valid = rows.every((x) => x.record);
  if (!compare || !valid || !counts || !rows.length)
    return { measures: requested, valid };
  for (const x of rows) {
    const { rate, value } = x.record!;
    x.values.record = { raw: rate, text: value, uncertain: false };
  }
  return { measures: [recordColumn(q.period)], valid };
}
// Join only requested final counts, in the first slot they occupied.
// Keep the original measures for tables, plots and structured data.
export function recordReading(
  all: (Measure & Reading)[],
  x: Sample,
  record: Sample["record"],
  period?: PeriodScope | null,
) {
  const pair = all.length >= 3 && recordPair(all);
  if (!pair || !finalCount(pair.first) || !finalCount(pair.other)) return all;
  if (
    !record ||
    [pair.first, pair.other].some(
      (c) => c.uncertain || c.raw !== x.values[c.key]?.raw,
    ) ||
    !matchingRecord(
      x,
      pair,
      all.find((c) => c.outcome === "win_pct"),
      record,
    )
  )
    return;
  return pair.together.map((c) =>
    c !== pair.first
      ? c
      : {
          ...recordColumn(period),
          raw: record.rate,
          text: record.value,
          uncertain: false,
        },
  );
}
function recordColumn(period?: PeriodScope | null): Measure {
  return {
    metric: "record",
    key: "record",
    basis: "record",
    outcome: "record",
    precision: 0,
    unit: "W–L",
    label: outcomeLabel("record", period)!,
  };
}
/** A win in a period-filtered sample and a quarter won are different events. */
export function resultWord(wl: "W" | "L", period?: PeriodScope | null) {
  return (period ? "full-game " : "") + (wl === "W" ? "wins" : "losses");
}

export function periodScoring(period: PeriodScope) {
  const unit =
    period === "quarters"
      ? "each quarter"
      : period === "halves"
        ? "each half"
        : period === "OT"
          ? "overtime"
          : period;
  return "Period results compare only points scored in " + unit + ".";
}

export function appearanceScope(a: Facts) {
  const p = a.period;
  if (
    !p ||
    p === "quarters" ||
    p === "halves" ||
    (a.dimension !== "outcome" &&
      !a.steps.some((s) => "wl" in s) &&
      !a.measures.some((m) => m.outcome && finalResult(m.outcome)))
  )
    return;
  if (a.subject === "player") return p + " appearances";
  if (p === "OT") return "Overtime games";
}
export function periodRecord(a: Facts, all: (Measure & Reading)[], n: number) {
  if (
    !a.period ||
    all.length < 2 ||
    all.length > 3 ||
    !all.every((c) => c.outcome && periodResult(c.outcome))
  )
    return;
  const w = all.find((c) => c.key === "period_wins")?.raw;
  const l = all.find((c) => c.key === "period_losses")?.raw;
  if (w == null || l == null) return;
  // One verified appearance per game. Each one is exactly a win, a
  // loss or a tie in the selected period. Require agreement if supplied.
  const t = n - w - l;
  if (
    t < 0 ||
    (all.length === 3 && all.find((c) => c.key === "period_ties")?.raw !== t)
  )
    return false;
  return { w, l, t, unit: a.period + " W–L–T", value: [w, l, t].join("–") };
}

// A quarter and the completed game have separate, exhaustive outcomes.
// Only verified credits in that exact appearance sample can be compared.
const partitions = {
  outcome: { wins: "W", losses: "L" },
  period_result: { period_wins: "W", period_losses: "L", period_ties: "T" },
};
export function consistentPeriods(x: Sample, measures: Measure[]) {
  if (!measures.some((c) => c.outcome && periodResult(c.outcome))) return true;
  if (!x.certain || !x.games || !Number.isSafeInteger(x.games)) return false;
  for (const [field, codes] of Object.entries(partitions)) {
    const result = x.groups[field];
    let n = 0,
      credited = 0;
    for (const [key, code] of Object.entries(codes)) {
      const c = measures.find((m) => m.outcome === key);
      if (!c) continue;
      const v = x.values[c.key];
      if (v.uncertain || !countMatches(x, c)) return false;
      if (result != null && v.raw !== (result === code ? x.games : 0))
        return false;
      n += v.raw!;
      credited++;
    }
    if (
      n > x.games ||
      (credited === Object.keys(codes).length && n !== x.games)
    )
      return false;
  }
  return true;
}
export function periodLines(a: Facts) {
  if (
    !a.comparable ||
    a.period === "quarters" ||
    a.period === "halves" ||
    a.measures.length < 2 ||
    !a.measures.every((c) => c.outcome && periodResult(c.outcome))
  )
    return;
  const lines = new Map<number, { value: string; unit: string }>();
  for (const x of a.rows) {
    const entry = periodRecord(
      a,
      a.measures.map((c) => ({ ...c, ...x.values[c.key] })),
      x.games!,
    );
    if (!entry) return;
    lines.set(x.drill, entry);
  }
  return lines;
}

export function creditLabel(c: Measure, v: Reading) {
  return c.outcome && v.raw === 1 && c.basis === "count"
    ? c.label.replace(/(loss)es$|s$/i, "$1")
    : c.label;
}

// Independent win/loss bounds do not establish a particular record. Only
// show supplied counts for the requested subject and the same denominator.
export function boundedOutcomes(a: Facts) {
  const { scope: q, source: r, measures, rows } = a;
  if (
    !q ||
    !rows.length ||
    (a.purpose !== "single" && !(a.subjects && a.purpose === "comparison")) ||
    !a.namedSamples ||
    !a.whole ||
    !a.coverage.excluded
  )
    return;
  if (
    "kind" in q &&
    (!("view" in r) ||
      q.compute?.length ||
      q.window ||
      q.member ||
      q.boundary ||
      q.opposed ||
      q.subtotals?.length ||
      q.grid ||
      q.bands?.length ||
      q.by?.join() !== a.subject ||
      r.request.stages.length !== 1 ||
      !r.membership_complete ||
      r.stages[0]?.complete !== false ||
      r.complete !== false ||
      q.name !== r.view ||
      q.measures.length !== measures.length ||
      !q.measures.every((k) => measures.some((c) => c.key === k)))
  )
    return;
  const proofs = rows.map((x) =>
    "kind" in q && "keys" in x.row && x.games == null
      ? variableRecord(a, x)
      : observedRecord(x, measures, a.coverage.excluded!),
  );
  if (!proofs.every((p) => p != null)) return;
  return {
    record: proofs.every((p) => p.record),
    fixedRate:
      proofs.some((p) => p.fixedRate) &&
      !rows.some((x) =>
        measures.some((c) => c.outcome === "win_pct" && x.values[c.key]?.range),
      ),
    forSample(x: Sample) {
      return proofs[rows.indexOf(x)];
    },
  };
}

// A confirmed set or the games protocol's verified subset. A known
// subtotal does not identify a possible final score. Check every side
// against its own sample before showing a record or any bounds.
function observedRecord(x: Sample, measures: Measure[], excluded: number) {
  const n = x.games,
    row = x.row,
    e = row.evidence;
  if (
    !n ||
    !Number.isSafeInteger(n) ||
    n < 1 ||
    e?.uncertain_measures.includes("games") ||
    e?.value_ranges.games
  )
    return;
  const box = "sample" in row ? row.sample : undefined;
  const score = box && recordLine(n, box.wins, box.losses);
  if (box && (!score || box.team_games !== n)) return;
  let w: number | undefined, l: number | undefined, pct: number | undefined;
  for (const m of measures) {
    if (!m.outcome) continue;
    const v = x.values[m.key];
    if (
      !v ||
      v.raw == null ||
      v.missing ||
      !Number.isFinite(v.raw) ||
      v.uncertain !== !!v.range
    )
      return;
    const span = v.range;
    if (
      span &&
      (!box ||
        !e ||
        !("sample_complete" in e) ||
        e.sample_complete ||
        !e.uncertain_measures.includes(m.key) ||
        !(span[0] < span[1]) ||
        v.raw < span[0] ||
        v.raw > span[1])
    )
      return;
    if (finalCount(m)) {
      if (
        !countMatches(x, m) ||
        (span &&
          (span[0] !== v.raw ||
            !Number.isSafeInteger(span[1]) ||
            span[1] > v.raw + excluded))
      )
        return;
      if (m.outcome === "wins") w = v.raw;
      else l = v.raw;
    } else if (m.basis === "record") {
      if (!score || v.raw !== score.rate || v.text !== score.value || span || e)
        return;
      w = score.wins;
      l = score.losses;
    } else if (m.outcome === "win_pct" && m.basis === "fraction") {
      const won = v.inputs?.[0];
      if (
        won == null ||
        !Number.isSafeInteger(won) ||
        won < 0 ||
        won > n ||
        v.inputs?.[1] !== n ||
        v.raw !== won / n ||
        (score && v.raw !== score.rate)
      )
        return;
      const rates = e?.rate_ranges?.win_pct;
      if (span || rates) {
        const [wins, gp] = rates ?? [];
        if (
          !gp ||
          gp[0] !== n ||
          !Number.isSafeInteger(gp[1]) ||
          gp[1] <= n ||
          gp[1] > n + excluded ||
          (wins &&
            (wins[0] !== won ||
              !Number.isSafeInteger(wins[1]) ||
              wins[1] < won ||
              wins[1] - won > gp[1] - n)) ||
          (span && (span[0] < 0 || span[1] > 1))
        )
          return;
      }
      pct = won;
    } else return;
  }
  if (
    (w != null && l != null && w + l !== n) ||
    (pct != null && ((w != null && pct !== w) || (l != null && pct + l !== n)))
  )
    return;
  return { fixedRate: false, record: w != null && l != null };
}

function variableRecord(a: Facts, x: Sample) {
  if (!("keys" in x.row)) return;
  const { measures } = a;
  const g = x.row.evidence.value_ranges.games;
  if (
    !g ||
    g.length !== 2 ||
    !x.row.evidence.uncertain_measures.includes("games") ||
    x.games != null ||
    typeof g[0] !== "number" ||
    typeof g[1] !== "number" ||
    !Number.isSafeInteger(g[0]) ||
    !Number.isSafeInteger(g[1]) ||
    g[0] < 1 ||
    g[0] >= g[1] ||
    g[1] - g[0] > (a.coverage.excluded ?? 0)
  )
    return;
  const high = g[1];
  const counts = new Map<string, readonly [number, number]>();
  let fixedRate = false;
  for (const c of measures) {
    if (!c.outcome) continue;
    const v = x.values[c.key];
    // A reported 0% remains true with zero wins and a positive
    // denominator in every possible sample. No missing value is filled.
    if (
      c.metric === "win_pct" &&
      v.raw === 0 &&
      v.inputs?.[0] === 0 &&
      !x.row.evidence.rate_ranges?.win_pct?.[0] &&
      !x.row.evidence.uncertain_measures.includes(c.key) &&
      !x.row.evidence.value_ranges[c.key]
    )
      fixedRate = true;
    const limits =
      v.range ??
      (v.raw != null && (!v.uncertain || (c.metric === "win_pct" && fixedRate))
        ? ([v.raw, v.raw] as const)
        : undefined);
    if (
      !limits ||
      limits.length !== 2 ||
      c.metric !== c.key ||
      !limits.every(Number.isFinite) ||
      limits[0] < 0 ||
      limits[1] < limits[0] ||
      v.missing
    )
      return;
    if (c.metric === "win_pct" && c.basis === "fraction") {
      if (limits[1] > 1) return;
      const rate = x.row.evidence.rate_ranges?.win_pct;
      if (!rate || rate[1]?.[0] !== g[0] || rate[1][1] !== g[1]) return;
      const w = rate[0] ?? [v.inputs?.[0], v.inputs?.[0]];
      if (
        !w.every(
          (n) =>
            typeof n === "number" &&
            Number.isSafeInteger(n) &&
            n >= 0 &&
            n <= high,
        )
      )
        return;
    } else if (
      (c.key === "wins" || c.key === "losses") &&
      c.basis === "count" &&
      limits.every(Number.isSafeInteger) &&
      limits[1] <= g[1]
    ) {
      counts.set(c.key, limits);
    } else return;
  }
  const w = counts.get("wins"),
    l = counts.get("losses");
  if (
    w &&
    l &&
    (w[0] + l[0] > g[0] ||
      w[1] + l[1] < g[1] ||
      w[1] + l[0] > g[1] ||
      w[0] + l[1] > g[1])
  )
    return;
  return { fixedRate, record: !!(w && l) };
}
