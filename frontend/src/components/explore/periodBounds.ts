import { annotation, type NoteSource } from "../../api/notes";
import type { GameResult } from "../../api/search";
import { bounds } from "../../lib/studyDisplay";
import { singleSubject } from "./singleSample";

function interval(pair?: [number, number] | null) {
  return pair && pair.every(Number.isFinite) && pair[0] < pair[1]
    ? pair
    : undefined;
}

// Unknown credits within a known set of games are different from an
// uncertain population. Use the engine's coupled output bounds, never the
// quotient of possible makes and attempts or the currently visible games.
export function periodBounds(r: GameResult) {
  const {
    request: q,
    rows: [row],
    period_measure: key,
  } = r;
  const e = row?.evidence;
  const totalKey = "total_" + q.metric;
  const expected =
    q.calculation === "rate"
      ? q.metric
      : q.calculation === "average"
        ? "avg_" + q.metric
        : q.calculation === "total"
          ? totalKey
          : undefined;
  if (
    !q.period ||
    !key ||
    key !== expected ||
    q.analysis ||
    !singleSubject(r) ||
    r.complete !== false ||
    r.membership_complete !== true ||
    r.rank_complete === false ||
    r.excluded ||
    !e?.sample_complete ||
    !e.membership_complete ||
    !e.eligibility_complete ||
    !e.uncertain_measures.includes(key) ||
    !e.missing?.includes(key) ||
    [...e.uncertain_measures, ...e.missing].some(
      (k) => k !== key && !(q.calculation === "average" && k === totalKey),
    ) ||
    row.sample.games !== row.sample.performances ||
    row.answer_value != null ||
    (r.drill == null
      ? row.value !== null || r.offset || r.has_more
      : r.drill !== 0 || !Array.isArray(row.value))
  )
    return;
  const range = interval(e.value_ranges[key]);
  if (!range) return;
  const rate = q.calculation === "rate";
  const total = e.uncertain_measures.includes(totalKey)
    ? interval(e.value_ranges[totalKey])
    : undefined;
  const pair = e.rate_ranges?.[key];
  const attempts =
    rate &&
    !pair?.[0] &&
    row.sample.numerator != null &&
    ["fg_pct", "fg3_pct", "ft_pct"].includes(q.metric)
      ? interval(pair?.[1])
      : undefined;
  return {
    label:
      !rate &&
      q.calculation === "average" &&
      range[0].toFixed(2) !== range[1].toFixed(2)
        ? range.map((x) => x.toFixed(2)).join("–")
        : bounds(range, rate ? "fraction" : "number", 2),
    total,
    attempts,
  };
}

export function creditWarning(
  r: NoteSource,
  note: string,
  period: string | null | undefined,
  uncertain: boolean,
) {
  const info = annotation(r, note);
  if (info?.code !== "period_conflict" || !info.key) return note;
  const label =
    period === "quarters" || period?.startsWith("Q")
      ? "quarter"
      : period === "halves" || period?.startsWith("H")
        ? "half"
        : "period";
  const field =
    (
      {
        FGA: "field goal attempts",
        REB: "rebounds",
        BLK: "blocks",
        AST: "assists",
        PTS: "points",
      } as Record<string, string>
    )[info.key] ?? info.key;
  return (
    "Final box scores and period totals disagree on " +
    field +
    ". " +
    (uncertain
      ? "We can’t tell which " + label + " changed."
      : "The result for this " + label + " is still confirmed.")
  );
}
