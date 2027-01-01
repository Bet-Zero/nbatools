import { annotation } from "../../api/notes";
import type { StudyResult, StudyRow } from "../../api/study";
import { dateSpan, shortDate, validDate } from "../../lib/displayDates";
import { displayGap, scaleValue, verifiedChange } from "../../lib/quantities";
import { amount, plural } from "../../lib/resultDisplay";
import { outcomeRange, rateLabels } from "../../lib/studyDisplay";
import { linkedVolume, type linkedMetrics } from "./linkedMetrics";

type Fields = NonNullable<ReturnType<typeof linkedMetrics>>;
type Source = Fields[number]["now"];
type Limits = [number, number];

function numeric(x: unknown): x is number {
  return typeof x === "number" && Number.isFinite(x);
}
export function limits(row: StudyRow, key: string): Limits | undefined {
  const v = row.values[key];
  const r = row.evidence.value_ranges[key];
  if (!r) return numeric(v) ? [v, v] : undefined;
  const [l, h] = r;
  if (r.length === 2 && v === null && numeric(l) && numeric(h) && l < h)
    return [l, h];
}

function calendar(row: StudyRow, x: Source, games: Limits) {
  const endpoint = (name: string) => {
    const key = x.stage.name + "." + name + "_date",
      value = row.values[key];
    const pair = row.evidence.value_ranges[key];
    if (!pair)
      return validDate(value)
        ? { low: value, high: value, text: shortDate(value) }
        : undefined;
    const [lo, hi] = pair;
    if (
      pair.length !== 2 ||
      value !== null ||
      !validDate(lo) ||
      !validDate(hi) ||
      lo >= hi
    )
      return;
    return { low: lo, high: hi, text: dateSpan(lo, hi) };
  };
  const first = endpoint("first"),
    last = endpoint("last");
  if (
    !first ||
    !last ||
    first.low > last.low ||
    first.high > last.high ||
    (x.stage.start_date && first.low < x.stage.start_date) ||
    (x.stage.end_date && last.high > x.stage.end_date) ||
    games[1] < 1
  )
    return;
  const dates =
    first.low === first.high && last.low === last.high
      ? dateSpan(first.low, last.low)
      : "First game " + first.text + " · Last game " + last.text;
  return { first: first.text, last: last.text, dates };
}

// A range of attempts is not a rate. Preserve the supplied volume
// separately and never combine an endpoint from each input as a box.
function volume(row: StudyRow, x: Source, raw: Limits, games: Limits) {
  const inputs = row.rate_inputs?.[x.ref];
  if (!inputs || inputs.length !== 2) return;
  const pairs = row.evidence.rate_ranges?.[x.ref];
  if (!pairs?.some(Boolean)) {
    if (raw[0] !== raw[1]) return;
    return linkedVolume(x.stat.metric, inputs, raw[0], games[0]);
  }
  if (
    pairs.length !== 2 ||
    inputs.some(
      (v, i) =>
        pairs[i] &&
        (pairs[i].length !== 2 ||
          (v != null && (v < pairs[i][0] || v > pairs[i][1]))),
    ) ||
    !["fg_pct", "ft_pct", "fg3_pct"].includes(x.stat.metric) ||
    raw[0] < 0 ||
    raw[1] > 1
  )
    return;
  const [n, d] = inputs.map((v, i) => pairs[i] ?? [v, v]);
  if (
    !n ||
    !d ||
    ![n, d].every(
      ([lo, hi]) =>
        numeric(lo) &&
        numeric(hi) &&
        Number.isSafeInteger(lo) &&
        Number.isSafeInteger(hi) &&
        lo >= 0 &&
        hi >= lo,
    ) ||
    d[0] == null ||
    d[1] == null ||
    n[1] == null ||
    n[0] == null ||
    d[0] <= 0 ||
    n[1] > d[1] ||
    raw[0] < n[0] / d[1] - 1e-12 ||
    raw[1] > n[1] / d[0] + 1e-12
  )
    return;
  return rateLabels(row, x.ref)?.join(" / ");
}
function reading(row: StudyRow, x: Source) {
  const raw = limits(row, x.ref);
  const g = x.stage.name + ".games",
    games = limits(row, g);
  if (
    !raw ||
    !games ||
    row.values[g] === 0 ||
    !games.every(Number.isSafeInteger) ||
    games[0] < 1
  )
    return;
  const detail =
    x.basis === "fraction" ? volume(row, x, raw, games) : undefined;
  if (x.basis === "fraction" && !detail) return;
  const value =
    raw[0] === raw[1]
      ? scaleValue(raw[0], x.basis)
      : outcomeRange(raw, x.key, x.basis === "fraction");
  return { raw, games, detail, value, unit: x.unit, key: x.key };
}

// The engine's supplied bounds are conservative. Validate them in
// operand order, without claiming that both extremes can occur together.
// Source limits are operands too. Shared offsets can change the gap
// without changing order. A midpoint is never evidence for a result.
export function differenceBand(
  now: Limits,
  base: Limits,
  d: Limits,
  basis: Parameters<typeof displayGap>[0],
  unit: string,
  rate: boolean,
  relative = false,
) {
  const kind = relative ? "relative" : rate ? "points" : "absolute";
  if (
    !verifiedChange(now[0], base[1], d[0], kind) ||
    !verifiedChange(now[1], base[0], d[1], kind)
  )
    return;
  const mode = relative ? "relative" : rate ? "points" : basis;
  const labels = d.map((n) =>
    n === 0 ? "0" : displayGap(mode, n, unit).signed + (relative ? "%" : ""),
  );
  if (labels[0] === labels[1]) {
    const exact = d.map((n) => (relative ? 100 * n : n));
    const [lo, hi] = exact.map(
      (n) =>
        (n < 0 ? "−" : "+") +
        Math.abs(n).toLocaleString("en-US", { maximumSignificantDigits: 6 }) +
        (relative ? "%" : ""),
    );
    if (lo === hi) return;
    labels.splice(0, 2, lo, hi);
  }
  return labels.join(" to ");
}

export function linkedInterval(row: StudyRow, f: Fields[number]) {
  const now = reading(row, f.now),
    base = reading(row, f.base),
    d = limits(row, f.id);
  if (!now || !base || !d || d[0] === d[1]) return;
  const { relative, rate, unit, key, deltaLabel } = f;
  const value = differenceBand(
    now.raw,
    base.raw,
    d,
    f.now.basis,
    unit,
    rate,
    relative,
  );
  if (!value) return;
  return {
    key,
    now,
    base,
    value,
    unit,
    relative,
    rate,
    deltaLabel,
    range: d,
    crosses: d[0] <= 0 && d[1] >= 0,
    cell: value + (rate && !relative ? " percentage points" : ""),
  };
}

export function linkedRanges(
  r: StudyResult,
  defs: Fields,
  labels: string[],
  notices: string[],
) {
  const [row] = r.rows;
  const e = row.evidence;
  const allowed = new Set(defs.flatMap((f) => [f.id, f.now.ref, f.base.ref]));
  const missing: { label: string; count: number }[] = [];
  const sides = [defs[0].now, defs[0].base];
  for (const [i, x] of sides.entries()) {
    const meta = r.stages.find((s) => s.name === x.stage.name);
    const count = meta?.excluded?.unresolved ?? 0;
    if (
      !meta ||
      !Number.isSafeInteger(count) ||
      count < 0 ||
      meta.complete !== (count === 0)
    )
      return;
    if (count) {
      missing.push({ label: labels[i], count });
    }
    const g = x.stage.name + ".games";
    if (r.columns[g]?.unit !== "games") return;
    for (const k of ["games", "first_date", "last_date"])
      allowed.add(x.stage.name + "." + k);
  }
  const keys = Object.keys(e.value_ranges);
  if (
    !e.membership_complete ||
    !e.eligibility_complete ||
    e.outcomes?.length ||
    !missing.length ||
    keys.length !== e.uncertain_measures.length ||
    e.uncertain_measures.some((k) => !keys.includes(k)) ||
    keys.some((k) => !allowed.has(k) || !e.uncertain_measures.includes(k)) ||
    Object.keys(row.values).some((k) => !allowed.has(k))
  )
    return;
  const fields = defs.map((d) => linkedInterval(row, d));
  if (!fields.every((v): v is NonNullable<typeof v> => !!v)) return;
  function side(index: number, key: "now" | "base") {
    const x = sides[index],
      g = fields[0]![key].games;
    const dates = calendar(row, x, g);
    if (!dates) return;
    const games =
      g[0] === g[1] ? amount(g[0]) : g.map((n) => amount(n)).join("–");
    return {
      ...dates,
      index,
      label: labels[index],
      stage: x.stage,
      games,
      count: games + (g[1] === 1 ? " game" : " games"),
      readings: fields.map((f) => f![key]),
      highlights: fields.slice(0, 2).map((f) => f![key]),
    };
  }
  const left = side(0, "now"),
    right = side(1, "base");
  if (!left || !right) return;
  const omitted =
    missing.length === 2 && missing[0].count === missing[1].count
      ? "Each log omits " + plural(missing[0].count, "unresolved game") + "."
      : missing
          .map(
            (m) =>
              m.label +
              " · " +
              plural(m.count, "unresolved game") +
              " omitted from the log.",
          )
          .join(" ");
  const captions = notices.filter((n) => {
    const info = annotation(r, n);
    return (
      info?.code === "marked_values" ||
      (info?.code === "unresolved_stage" &&
        sides.some(
          (x) =>
            x.stage.name === info.key &&
            r.stages.some(
              (t) => t.name === info.key && t.excluded.unresolved > 0,
            ),
        ))
    );
  });
  const crossed = fields.length === 1 && fields[0].crosses;
  const rounded = defs.some((f) => f.relative || f.now.basis !== "total")
    ? "Ranges use unrounded values."
    : "";
  return {
    fields,
    sides: [left, right] as const,
    captions,
    warning: [
      crossed && "The bounds do not establish a lead.",
      omitted,
      rounded,
    ]
      .filter(Boolean)
      .join(" "),
    notices: notices.filter((n) => !captions.includes(n)),
  };
}
