import { catalogFraction } from "../api/metricTerms";
import type { PeriodScope } from "../api/study";
import { amount, basketballNumber } from "./resultDisplay";

export type Basis =
  | "average"
  | "median"
  | "deviation"
  | "total"
  | "count"
  | "record"
  | "fraction"
  | "percent"
  | "points"
  | "relative"
  | "ratio"
  | "value";

// These are protocol units. Display captions, formula IDs and translated
// names are not evidence of a scale or a denominator.
export function unitBasis(unit: string): Basis {
  if (unit === "fraction") return "fraction";
  if (unit === "percentage points") return "points";
  if (unit === "relative change") return "relative";
  if (unit === "games") return "count";
  if (/\/(?:G|Q|H|half|OT(?: game)?|\d+ min)$/.test(unit)) return "average";
  return unit.includes("/") ? "ratio" : "value";
}
export function shootingBasis(basis: Basis) {
  return basis === "fraction" || basis === "record" || basis === "percent";
}

// Percentage tracks show a proportion of the full scale. An effective
// shooting rate can exceed 100%, so extend the common domain rather
// than clipping either bar. Other measures share a zero baseline, with
// an optional rounded endpoint for labeled chart ticks.
export function barDomain(values: number[], basis: Basis, ticks = false) {
  const low = Math.min(0, ...values);
  const peak = Math.max(0, ...values);
  if (shootingBasis(basis) && low >= 0) {
    const full = basis === "percent" ? 100 : 1;
    return {
      low,
      high: Math.max(full, Math.ceil(peak / (full / 2)) * (full / 2)),
    };
  }
  if (!ticks) return { low, high: peak };
  // A relative change is unbounded in either direction; small gains
  // need their own scale instead of a forced 100% endpoint.
  const step =
    peak > (basis === "relative" ? 0 : 1)
      ? 10 ** Math.floor(Math.log10(peak))
      : 1;
  return { low, high: Math.ceil(peak / step) * step || (low === 0 ? 1 : 0) };
}

export function minuteRate(scale: number) {
  return scale === 1 ? "per minute" : "per " + amount(scale) + " minutes";
}
export function scaleValue(n: number, basis: Basis, digits?: number) {
  if (digits != null)
    return n.toLocaleString("en-US", { maximumFractionDigits: digits });
  return (basis === "count" || basis === "total") && Number.isInteger(n)
    ? amount(n)
    : basketballNumber(n, basis === "fraction" || basis === "record");
}

const hundredths = new Intl.NumberFormat("en-US", {
  useGrouping: false,
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

// Only identify makes and attempts for a known literal shooting percentage
// when its inputs agree at source precision.
export function verifiedShots(
  pair: readonly (number | null | undefined)[] | undefined,
  rate: number | null | undefined,
): pair is readonly [number, number] {
  if (!pair) return false;
  const [made, attempts] = pair;
  return (
    made != null &&
    attempts != null &&
    Number.isSafeInteger(made) &&
    Number.isSafeInteger(attempts) &&
    attempts > 0 &&
    made >= 0 &&
    made <= attempts &&
    made / attempts === rate
  );
}

// A percentage is an operand only on the basis of its own sample.
// Weighted credits and player rates have non-integer denominators.
// The source can divide on exact ticks before sending those operands.
export function verifiedRate(
  metric: string,
  value: number | null | undefined,
  pair: readonly (number | null | undefined)[] | undefined,
  percent = false,
) {
  if (value == null || !Number.isFinite(value) || !pair || pair.length !== 2)
    return false;
  const maximum = catalogFraction(metric)?.maximum;
  if (maximum != null && value > maximum * (percent ? 100 : 1)) return false;
  if (
    [
      "fg_pct",
      "fg3_pct",
      "ft_pct",
      "win_pct",
      "double_double",
      "triple_double",
    ].includes(metric)
  )
    return verifiedShots(pair, value);
  const [a, b] = pair;
  if (
    a == null ||
    b == null ||
    !Number.isFinite(a) ||
    !Number.isFinite(b) ||
    b <= 0 ||
    a < 0
  )
    return false;
  if (
    metric === "efg_pct" &&
    (!Number.isSafeInteger(2 * a) || !Number.isSafeInteger(b) || a > 1.5 * b)
  )
    return false;
  if (
    metric === "fta_rate" &&
    (!Number.isSafeInteger(a) || !Number.isSafeInteger(b))
  )
    return false;
  return (
    Math.abs(((percent ? 100 : 1) * a) / b - value) <=
    Number.EPSILON * 8 * Math.abs(value)
  );
}

// Validate the supplied change at source precision. Retain the engine
// result (including exact rational differences), never a subtraction of
// the displayed labels or a guess about the direction of the comparison.
export function verifiedChange(
  now: number,
  base: number,
  d: number,
  type: "absolute" | "points" | "relative" | "signedRelative",
) {
  if (
    ![now, base, d].every(Number.isFinite) ||
    (type === "relative" && base <= 0) ||
    (type === "signedRelative" && base === 0)
  )
    return false;
  if (d === 0) return now === base;
  // Only an exact comparison of signed measures opts in. A negative
  // baseline reverses the sign of the ratio, not the operand order.
  const rises = type === "signedRelative" && base < 0 ? d < 0 : d > 0;
  if (rises ? now <= base : now >= base) return false;
  const relative = type === "relative" || type === "signedRelative";
  const restored =
    base + (relative ? base * d : type === "points" ? d / 100 : d);
  return (
    Math.abs(restored - now) <=
    1e-12 * Math.max(1, Math.abs(now), Math.abs(base))
  );
}

export function gapMagnitude(
  basis: Basis,
  difference: number,
  digits?: number,
) {
  if (digits != null) {
    const n = Math.abs(difference);
    const text = scaleValue(n, basis, digits);
    const small = n > 0 && text === "0";
    return {
      value: small ? scaleValue(10 ** -digits, basis, digits) : text,
      small,
    };
  }
  const scale =
    basis === "fraction" || basis === "record" || basis === "relative"
      ? 100
      : 1;
  const n = Math.abs(difference) * scale;
  const whole = basis === "count" || basis === "total";
  const ordinary =
    basis === "average" || shootingBasis(basis) || basis === "points";
  const value =
    whole && Number.isInteger(n)
      ? amount(n)
      : ordinary && n >= 0.1
        ? scale === 100
          ? basketballNumber(Math.abs(difference), true).slice(0, -1)
          : basketballNumber(n)
        : hundredths.format(n);
  const small = n > 0 && value === "0.00";
  return { value: small ? "0.01" : value, small };
}

// The headline and table keep basketball precision. If that makes a
// verified gap look wrong, use its exact fractions or extra digits. Only
// show an example when both operands support the *original* gap at
// its displayed precision. Never use these labels to supply a result.
type Credits = readonly (number | null | undefined)[] | undefined;
type RatioOperands = readonly [Credits, Credits];
function exactDivision(pair: Credits, raw: number) {
  if (pair?.length !== 2) return;
  const [a, b] = pair;
  if (
    a != null &&
    b != null &&
    Number.isSafeInteger(a) &&
    Number.isSafeInteger(b) &&
    a >= 0 &&
    b > 0 &&
    a / b === raw
  )
    return amount(a) + "/" + amount(b);
}
// Rounding twice can turn a displayed 3.9 into an apparent 4.0. A
// worked example must reproduce both headline numbers as well as the
// gap. Compare decimal integers so a half rounds away from zero.
function supportsReading(units: number, digits: number, label: string) {
  const decimal = label.replaceAll(",", "").replace("%", "").replace("−", "-");
  const places = decimal.split(".")[1]?.length ?? 0;
  if (places > digits) return false;
  const value = Number(decimal.replace(".", ""));
  return (
    Number.isSafeInteger(value) &&
    Math.sign(units) * Math.round(Math.abs(units) / 10 ** (digits - places)) ===
      value
  );
}
function illustration(
  basis: Basis,
  delta: number,
  label: string,
  value: string,
  readings: readonly [string, string],
  pair?: readonly [number, number],
  operands?: RatioOperands,
) {
  if (
    !pair ||
    basis === "relative" ||
    !verifiedChange(
      pair[0],
      pair[1],
      delta,
      basis === "points" ? "points" : "absolute",
    )
  )
    return;
  // For a box ratio, the two original counts are clearer than a
  // third level of decimal precision. Use only the same verified pair.
  if (basis === "ratio" && operands) {
    const left = exactDivision(operands[0], pair[0]),
      right = exactDivision(operands[1], pair[1]);
    if (left && right)
      return {
        high: delta > 0 ? left : right,
        low: delta > 0 ? right : left,
        label,
      };
  }
  const percent = shootingBasis(basis) || basis === "points";
  const scale = percent && basis !== "percent" ? 100 : 1;
  const places = value.split(".")[1]?.length ?? 0;
  const printed = Number(value.replaceAll(",", ""));
  const high = Math.max(...pair) * scale,
    low = Math.min(...pair) * scale;
  for (let digits = Math.max(2, places); digits <= 4; digits++) {
    const factor = 10 ** digits;
    const hi = Math.round(Math.abs(high) * factor) * Math.sign(high);
    const lo = Math.round(Math.abs(low) * factor) * Math.sign(low);
    if (!Number.isSafeInteger(hi) || !Number.isSafeInteger(lo)) return;
    const at = factor / 10 ** places;
    const expected = Math.round(printed * factor);
    if (
      hi === lo ||
      !supportsReading(hi, digits, readings[delta > 0 ? 0 : 1]) ||
      !supportsReading(lo, digits, readings[delta > 0 ? 1 : 0]) ||
      hi < lo + expected - at / 2 ||
      hi >= lo + expected + at / 2
    )
      continue;
    const formatter = new Intl.NumberFormat("en-US", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
    const show = (n: number) =>
      (n < 0 ? "(−" : "") +
      formatter.format(Math.abs(n) / factor) +
      (percent ? "%" : "") +
      (n < 0 ? ")" : "");
    return {
      high: show(hi),
      low: show(lo),
      label: basis === "record" ? "Win %" : label,
    };
  }
}

// The incoming delta is already in operand order. Never recover a
// difference by parsing, subtracting or reordering the visible labels.
export function displayGap(
  basis: Basis,
  delta: number,
  label: string,
  left?: string,
  right?: string,
  digits?: number,
  pair?: readonly [number, number],
  operands?: RatioOperands,
) {
  const rate = shootingBasis(basis) || basis === "points";
  const { small, value } = gapMagnitude(basis, delta, digits);
  const unit = rate ? "percentage points" : basis === "relative" ? "%" : label;
  const sign = delta < 0 ? "−" : "+";
  const signed = delta === 0 ? "Tie" : sign + (small ? "<" : "") + value;
  const magnitude = (small ? "less than " : "") + value;
  // Check display consistency only, including extra digits used to
  // distinguish nearly equal figures. Neither ranks nor values use this.
  const number = (text?: string) =>
    text
      ? Number(text.replaceAll(",", "").replace("%", "").replace("−", "-"))
      : NaN;
  const a = number(left),
    b = number(right);
  const rounding =
    !!delta &&
    Number.isFinite(a) &&
    Number.isFinite(b) &&
    (small
      ? a === b
      : Math.abs(Math.min(a, b) + number(value) - Math.max(a, b)) > 1e-9);
  const math =
    rounding && !small && left && right
      ? illustration(basis, delta, label, value, [left, right], pair, operands)
      : undefined;
  return {
    basis,
    delta,
    rate,
    unit,
    signed,
    magnitude,
    value,
    small,
    rounding,
    math,
  };
}
export type DisplayGap = ReturnType<typeof displayGap>;

// A period changes the credits in the box, but team results remain final
// unless the requested measure explicitly compares the two period scores.
export function periodResult(key: string) {
  return (
    key === "period_wins" || key === "period_losses" || key === "period_ties"
  );
}
export function finalResult(key: string) {
  return (
    key === "wins" || key === "losses" || key === "record" || key === "win_pct"
  );
}
export function outcomeLabel(key: string, period?: PeriodScope | null) {
  if (periodResult(key) && period) {
    const where =
      period === "quarters" ? "Quarter" : period === "halves" ? "Half" : period;
    return where + " " + key.slice("period_".length);
  }
  if (!finalResult(key)) return;
  const unit = key === "record" ? "W–L" : key === "win_pct" ? "win %" : key;
  return period ? "Final " + unit : unit[0].toUpperCase() + unit.slice(1);
}

// A game has one final outcome. Team records and the final outcomes of
// player appearances use this denominator even on a period-filtered sample.
export function recordLine(
  games: number | undefined,
  wins?: number | null,
  losses?: number | null,
) {
  if (
    !games ||
    !Number.isSafeInteger(games) ||
    games < 1 ||
    wins == null ||
    losses == null ||
    !Number.isSafeInteger(wins) ||
    !Number.isSafeInteger(losses) ||
    wins < 0 ||
    losses < 0 ||
    wins + losses !== games
  )
    return;
  const rate = wins / games;
  return {
    wins,
    losses,
    rate,
    percent: basketballNumber(rate, true),
    value: amount(wins) + "–" + amount(losses),
  };
}

export function roundingExample(g: DisplayGap | undefined, directed = false) {
  if (!g?.math) return;
  const { high, low, label } = g.math;
  const reverse = directed && g.delta < 0;
  return (
    label +
    " · " +
    (reverse ? low : high) +
    " − " +
    (reverse ? high : low) +
    " ≈ " +
    (reverse ? "−" : "") +
    g.value +
    (g.rate ? " pp" : "")
  );
}
