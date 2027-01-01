import { ratioEvidence } from "../../lib/creditRatio";
import { credits, creditNoun } from "../../api/metricTerms";
import { distribution } from "../../lib/studyGameField";
import { minuteRate, verifiedShots } from "../../lib/quantities";
import { periodResult } from "./outcome";
import type { Sample } from "./answer";
import type { Measure, Reading } from "./answerMeasures";
import { metricLabels } from "../../api/search";
import { amount, plural, doubleName } from "../../lib/resultDisplay";
import {
  efficiency,
  efficiencyLabel,
  freeThrowRate,
  shootingInputs,
} from "../../lib/shooting";
import { periodName, shootingPhrase } from "./gameScope";

export const nouns: Record<string, string> = {
  ...credits,
  minutes: "minutes",
  fg3m: "threes",
  fgm: "field goals",
  ftm: "free throws",
  games: "games",
  wins: "wins",
  losses: "losses",
};
export function distributionName(
  c: Pick<Measure, "metric" | "basis">,
  part?: import("./answer").Facts["period"],
  value?: string,
) {
  if (!distribution(c.basis)) return;
  const credit = c.metric === "plus_minus" ? "plus/minus" : nouns[c.metric];
  if (!credit) return;
  const prefix =
    part && part !== "quarters" && part !== "halves"
      ? periodName[part] + " "
      : "";
  const name = prefix + credit;
  const plusMinus = c.metric === "plus_minus";
  return {
    phrase:
      c.basis === "median"
        ? "median " + (plusMinus ? "" : "number of ") + name
        : "standard deviation in " + name,
    credit: prefix + (plusMinus ? credit : creditNoun(credit, Number(value))),
    plusMinus,
  };
}
/** Prose for a single credit. Numeric readings keep their signed units. */
export function spokenCredit(magnitude: string) {
  return magnitude === "1.0" ? "one" : magnitude;
}
// Totals count occurrences. A frequency for the same statistic
// is compared in percentage points, never in games.
export function countedEvent(c: Pick<Measure, "metric" | "basis">) {
  return c.basis === "total" ? doubleName(c.metric) : undefined;
}

// A margin is signed and cannot be described as a quantity a player accumulated.
export function signedTerm(
  c: Pick<Measure, "metric" | "basis" | "perMinutes">,
) {
  if (
    c.metric !== "plus_minus" ||
    (c.basis !== "total" && c.basis !== "average")
  )
    return;
  return c.perMinutes
    ? "plus/minus " + minuteRate(c.perMinutes)
    : c.basis + " plus/minus";
}
export function differenceWords(
  col: Measure,
  magnitude: string,
  part: import("./answer").Facts["period"],
) {
  const event = countedEvent(col);
  const plural = event
    ? event + "s"
    : col.outcome && periodResult(col.outcome)
      ? col.label
      : nouns[col.metric];
  const noun = plural && creditNoun(plural, Number(magnitude));
  const average = col.basis === "average";
  const ordinary =
    (col.combination || noun) &&
    (average || col.basis === "total" || col.basis === "count");
  const period =
    part === "quarters"
      ? "quarter"
      : part === "halves"
        ? "half"
        : part && periodName[part].replace("-", " ");
  const basis = col.perMinutes
    ? " " + minuteRate(col.perMinutes)
    : part
      ? " in " + (part === "OT" ? "" : "the ") + period
      : " per game";
  // A total for one period must not read as a season total.
  const single = part && part !== "quarters" && part !== "halves";
  return {
    ordinary,
    average,
    basis: average || (single && col.basis === "total") ? basis : "",
    noun: col.combination ?? noun,
  };
}
// A formula heading belongs beside a number. A sentence names the rate.
export const rateNames: Record<string, string> = {
  ts_pct: "true shooting percentage",
  efg_pct: "effective field goal percentage",
  fta_rate: "free throw rate",
};
export const shot: Record<string, string> = {
  fg_pct: "from the field",
  fg3_pct: "from three",
  ft_pct: "from the line",
};
export { verifiedShots } from "../../lib/quantities";
// Exact rates can have uncertain volume. Display the engine's stated
// rate only if both components bound it and the rate itself is settled.
// Never derive a percentage by dividing independent range endpoints.
export function variableVolume(x: Sample, c: Measure, recordValidated = false) {
  const e = x.row.evidence,
    k = c.key === "primary" ? c.metric : c.key;
  const v = x.values[c.key],
    pair = e?.rate_ranges?.[k];
  if (
    !pair ||
    !e ||
    (!shot[c.metric] && c.outcome !== "win_pct") ||
    e.uncertain_measures.includes(k) ||
    e.value_ranges[k] ||
    v.range ||
    v.raw == null ||
    !Number.isFinite(v.raw) ||
    v.raw < 0 ||
    v.raw > 1
  )
    return;
  const [made, total] = v.inputs ?? [];
  const n = pair[0] ?? (made != null ? [made, made] : null);
  const d = pair[1];
  if (
    !n ||
    !d ||
    n.length !== 2 ||
    d.length !== 2 ||
    ![...n, ...d].every(Number.isSafeInteger) ||
    n[0] < 0 ||
    d[0] < 1 ||
    n[0] > n[1] ||
    d[0] >= d[1] ||
    n[0] > d[0] ||
    n[1] > d[1] ||
    !verifiedShots([n[0], d[0]], v.raw) ||
    !verifiedShots([n[1], d[1]], v.raw) ||
    (made != null && (made < n[0] || made > n[1])) ||
    (total != null && (total < d[0] || total > d[1]))
  )
    return;
  if (
    c.outcome === "win_pct" &&
    !recordValidated &&
    !d.every((b, i) => e.value_ranges.games?.[i] === b)
  )
    return;
  if (total != null && made != null && !verifiedShots(v.inputs, v.raw)) return;
  return d;
}

// Independent bounds on makes and attempts are only outer limits, not
// attainable pairs. Reject a quoted percentage outside these limits. A
// present, verified rate still has to equal its own makes / attempts.
export function plausibleShots(
  v: Reading,
  ranges?: readonly ([number, number] | null)[],
) {
  if (v.raw != null && !verifiedShots(v.inputs, v.raw)) return false;
  if (!v.range) return v.raw != null && !ranges?.some(Boolean);
  const [lo, hi] = v.range;
  const [n, d] = v.inputs ?? [];
  const made = ranges?.[0] ?? (n != null ? [n, n] : undefined);
  const attempts = ranges?.[1] ?? (d != null ? [d, d] : undefined);
  if (
    !made ||
    !attempts ||
    !made.every(Number.isSafeInteger) ||
    !attempts.every(Number.isSafeInteger) ||
    made[0] < 0 ||
    attempts[0] <= 0 ||
    made[0] > attempts[0] ||
    made[1] > attempts[1] ||
    lo < 0 ||
    hi > 1 ||
    hi <= lo
  )
    return false;
  return lo >= made[0] / attempts[1] && hi <= made[1] / attempts[0];
}

// Keep the original inputs on the sample. A line joins only its
// requested readings with their units, in the resolved order.
export function sampleLine(x: Sample, measures: Measure[]) {
  return measures.map((m) => ({ ...m, ...x.values[m.key] }));
}

export function supportingStats(remaining: (Measure & Reading)[]) {
  if (!remaining.length || remaining.length > 2) return;
  return remaining.map((v) => {
    if (v.raw == null) return v.label + " unavailable";
    const pair = readingAttempts(v, v);
    return (
      v.text +
      " " +
      (shot[v.metric] || v.label) +
      (pair ? " (" + pair + ")" : "")
    );
  });
}

const list = new Intl.ListFormat("en");
export const boxAverages = new Set([
  "pts",
  "reb",
  "ast",
  "stl",
  "blk",
  "tov",
  "oreb",
  "dreb",
  "minutes",
  "pf",
]);

// A single appearance or an explicit total can be stated as box-score
// counts. Preserve the requested basis and unit in the hero.
export function boxCount(metric: string, value?: number | null) {
  if (value == null || value < 0 || !Number.isSafeInteger(value)) return;
  const shot = shootingPhrase(metric, amount(value), "total");
  if (shot) return shot;
  if (!boxAverages.has(metric)) return;
  const label = metricLabels[metric as keyof typeof metricLabels].toLowerCase();
  return {
    verb:
      metric === "pts"
        ? " scored "
        : metric === "blk"
          ? " blocked "
          : metric === "minutes"
            ? " played "
            : " had ",
    figure: plural(value, metric === "blk" ? "shot" : label.replace(/s$/, "")),
  };
}

export function boxAverage(metric: string, value: string) {
  const shot = shootingPhrase(metric, value, "average");
  if (shot) return shot;
  if (!boxAverages.has(metric)) return;
  const label = metricLabels[metric as keyof typeof metricLabels].toLowerCase();
  return {
    verb: " averaged ",
    figure: value + " " + creditNoun(label, Number(value)),
  };
}

// A volume line combines makes, attempts and (optionally) accuracy. Use the
// returned rate, not the ratio of the two rounded per-game figures. Never
// pair different shot types, per-game makes with total attempts, or a
// percentage with an unrelated pair of inputs.
type LineEntry = Pick<Reading, "raw" | "text" | "inputs"> &
  Pick<Measure, "metric" | "basis" | "key" | "perMinutes">;

export function volumePhrase(n: number, columns: LineEntry[]) {
  const make = columns.find((c) => /^(?:fg3?|ft)m$/.test(c.metric));
  if (!make) return;
  const kind = make.metric.slice(0, -1);
  const attempt = columns.find((c) => c.metric === kind + "a");
  const rate = columns.find(
    (c) => c.basis === "fraction" && c.key === kind + "_pct",
  );
  if (!attempt || columns.length !== (rate ? 3 : 2)) return;
  const average = make.basis === "average";
  if ((!average && make.basis !== "total") || attempt.basis !== make.basis)
    return;
  const made = make.raw,
    taken = attempt.raw;
  if (
    made == null ||
    taken == null ||
    !Number.isFinite(made) ||
    !Number.isFinite(taken) ||
    taken <= 0 ||
    made < 0 ||
    made > taken ||
    !Number.isSafeInteger(n) ||
    n < 1
  )
    return null;
  const single = !average || n === 1;
  if (single && (!Number.isSafeInteger(made) || !Number.isSafeInteger(taken)))
    return null;
  let overall;
  if (rate) {
    const pair = rate.inputs;
    if (!verifiedShots(pair, rate.raw)) return null;
    const [hits, shots] = pair;
    const divisor = average ? n : 1;
    if (hits / divisor !== made || shots / divisor !== taken) return null;
    if (!single)
      overall = "Total made · " + amount(hits) + " of " + amount(shots);
  }
  const noun = shootingPhrase(make.metric, make.text, "total")!;
  const figure = single
    ? amount(made) +
      " of " +
      plural(
        taken,
        metricLabels[attempt.metric as keyof typeof metricLabels]
          .toLowerCase()
          .replace(/s$/, ""),
      )
    : noun.figure + " on " + attempt.text + " attempts";
  return {
    verb: single ? "made" : "averaged",
    figure: figure + (rate ? " (" + rate.text + ")" : ""),
    overall,
  };
}

// A single verb cannot govern both a total and a per-game average.
// Likewise free throw frequency isn't an accuracy, even beside FT%.
function mixedPair(n: number, columns: LineEntry[]) {
  if (
    columns.length !== 2 ||
    columns[0].metric === columns[1].metric ||
    !(
      columns.some((c) => c.metric === "fta_rate") ||
      (columns.some((c) => c.basis === "total") &&
        columns[0].basis !== columns[1].basis)
    )
  )
    return;
  const [left, right] = columns.map((c) => {
    if (c.basis === "total" || (c.basis === "average" && n === 1))
      return boxCount(c.metric, c.raw);
    if (c.basis === "average" && boxAverages.has(c.metric))
      return boxAverage(c.metric, c.text);
    if (c.basis !== "fraction") return;
    if (shot[c.metric] && verifiedShots(c.inputs, c.raw))
      return { verb: " shot ", figure: c.text + " " + shot[c.metric] };
    if (c.metric === "fta_rate" && !freeThrowRate(c.inputs, c.raw)) return;
    return shootingPhrase(c.metric, c.text, "rate");
  });
  if (left && right)
    return {
      verb: left.verb.trim(),
      figure: left.figure + " and" + right.verb + right.figure,
    };
}

export function combinedPhrase(
  n: number,
  columns: LineEntry[],
): { verb: string; figure: string; overall?: string } | undefined {
  if (
    columns.length < 2 ||
    columns.some((c) => c.perMinutes || !Number.isFinite(c.raw))
  )
    return;
  const pair = mixedPair(n, columns);
  if (pair) return pair;
  const volume = volumePhrase(n, columns);
  if (volume !== undefined) return volume ?? undefined;
  const countable = (c: LineEntry) =>
    boxAverages.has(c.metric) || /^(?:fg3?|ft)[ma]$/.test(c.metric);
  const labelFor = (c: LineEntry) =>
    metricLabels[c.metric as keyof typeof metricLabels]
      .toLowerCase()
      .replace(/ made$/, "");
  const averages = columns.filter((c) => c.basis === "average" && countable(c));
  const rates = columns.filter((c) => c.basis === "fraction" && shot[c.metric]);
  const calculated = columns.flatMap((c) =>
    c.basis === "fraction" && efficiency(c.metric)
      ? [efficiencyLabel(c.metric) + " of " + c.text]
      : [],
  );
  if (columns.every((c) => c.basis === "total" && countable(c))) {
    return {
      verb: "totaled",
      figure: list.format(
        columns.map((c) => {
          const label = labelFor(c);
          return c.text + " " + creditNoun(label, c.raw!);
        }),
      ),
    };
  }
  if (averages.length + rates.length + calculated.length !== columns.length)
    return;
  const detail = calculated.length ? " with " + list.format(calculated) : "";
  const shooting = list.format(rates.map((c) => c.text + " " + shot[c.metric]));
  if (!averages.length)
    return shooting
      ? { verb: "shot", figure: shooting + detail }
      : { verb: "had", figure: list.format(calculated) };
  const single = n === 1 && averages.every((c) => boxCount(c.metric, c.raw));
  const counting = list.format(
    averages.map((c) => {
      const label = labelFor(c);
      return single
        ? plural(c.raw!, label.replace(/s$/, ""))
        : c.text + " " + label;
    }),
  );
  const verb = single ? "had" : "averaged";
  if (rates[0] === columns[0])
    return {
      verb: "shot",
      figure: shooting + " and " + verb + " " + counting + detail,
    };
  return {
    verb,
    figure: counting + (shooting ? " while shooting " + shooting : "") + detail,
  };
}

export function attemptsLabel(x: Sample, c: Measure) {
  return readingAttempts(x.values[c.key], c);
}
export function readingAttempts(v: Reading, c: Measure) {
  if (shot[c.metric] && !v.uncertain && verifiedShots(v.inputs, v.raw))
    return amount(v.inputs[0]) + "/" + amount(v.inputs[1]);
}

// Collapse a supporting total only when the same number is already
// shown in the primary make/attempt line. Keep all source columns.
export function withShotBasis(x: Sample, columns: Measure[]) {
  const [c] = columns;
  if (!c || !shot[c.metric]) return columns;
  const { inputs, raw, uncertain } = x.values[c.key];
  if (uncertain || !verifiedShots(inputs, raw)) return columns;
  const made = c.metric.replace("_pct", "m");
  const attempts = c.metric.replace("_pct", "a");
  return columns.filter((m) => {
    if (m.basis !== "total" || x.values[m.key].uncertain) return true;
    const total = x.values[m.key].raw;
    return !(
      (m.metric === made && total === inputs[0]) ||
      (m.metric === attempts && total === inputs[1])
    );
  });
}
// Keep each shooting fraction beside its own rate. Weighted measures,
// provisional evidence and incomplete pairs keep their labeled basis.
export function shotLine(x: Sample, columns: Measure[]) {
  if (!x.certain || columns.length < 2) return;
  const pairs = new Map<string, string>();
  for (const c of columns) {
    if (c.basis !== "fraction" || !shot[c.metric]) return;
    const basis = attemptsLabel(x, c);
    if (!basis) return;
    pairs.set(c.key, basis);
  }
  return pairs;
}

export function sampleBasis(
  sample: Sample,
  columns: Measure[],
  compact = columns.length > 1,
) {
  if (sample.record && columns.length === 1 && columns[0].basis === "record")
    return sample.record.percent + " wins";
  const clock = columns.find((c) => c.perMinutes);
  const { row } = sample;
  if (columns.every((c) => efficiency(c.metric))) {
    const support = shootingInputs(
      row,
      columns.some((c) => c.metric === "ts_pct") ? "ts_pct" : "efg_pct",
    );
    return support.volume === "Attempts unavailable" ? "" : support.volume;
  }
  return columns
    .flatMap((c) => {
      // A final record can be a coordinated reading of wins and
      // losses. It has no separate attempts column.
      // Usage, rebound and assist opportunities are weighted exposures.
      // Showing those as makes/attempts changes their meaning.
      if (c.perMinutes)
        return clock === c && sample.minuteBasis ? [sample.minuteBasis] : [];
      if (c.basis === "record" || c.basis === "percent") return [];
      const v = sample.values[c.key];
      if (c.quotient && !v.uncertain && v.inputs)
        return [ratioEvidence(c.quotient, v.inputs[0]!, v.inputs[1]!, compact)];
      if (v.intervals != null)
        return [
          v.intervals === 0
            ? "No earlier selected game"
            : plural(v.intervals, "interval"),
        ];
      if (!v.inputs || efficiency(c.metric)) return [];
      if (c.metric === "fta_rate") {
        const volume = freeThrowRate(v.inputs, v.raw);
        return volume && (!v.uncertain || v.noAttempts) ? [volume] : [];
      }
      const [n, d] = v.inputs;
      if (n == null || d == null) return [];
      if (
        c.metric === "win_pct" &&
        n >= 0 &&
        n <= d &&
        Number.isInteger(n) &&
        Number.isInteger(d) &&
        d > 0 &&
        v.raw === n / d
      )
        return [amount(n) + " of " + plural(d, "game") + " won"];
      const field =
        c.metric === "fg3_pct"
          ? "3PM/3PA"
          : c.metric === "fg_pct"
            ? "FGM/FGA"
            : c.metric === "ft_pct"
              ? "FTM/FTA"
              : c.label;
      if (!v.uncertain && shot[c.metric] && !verifiedShots([n, d], v.raw))
        return [];
      const zero = d === 0 ? " · No attempts" : "";
      return [
        ("sample" in row && !row.rate_inputs ? "" : field + " ") +
          amount(n) +
          "/" +
          amount(d) +
          zero,
      ];
    })
    .join(" · ");
}
