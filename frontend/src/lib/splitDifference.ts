import { teamMean } from "./gameContext";
import { recordLine, verifiedChange, verifiedRate } from "./quantities";
import type { GameRequest, GameResult, ResultRow } from "../api/search";
import catalog from "../api/statLines.json";
import { validDirection } from "./answerLink";
import { percentages, advanced, sampleKeys } from "./search";

export function firstOperand(q: GameRequest) {
  return q.split_difference === "without_minus_with" ? "without" : "with";
}
const sides = {
  outcome: ["W", "L"],
  venue: ["home", "away", "neutral"],
  role: ["starter", "bench"],
};
export function sideOrder(field?: string | null) {
  if (field === "role" || field === "venue" || field === "outcome")
    return sides[field];
}
export function splitDimension(q: GameRequest) {
  const [subject, by, ...rest] = sampleKeys(q);
  if (
    subject === (q.subject ?? "player") &&
    !rest.length &&
    (by === "outcome" || by === "venue" || by === "role")
  )
    return by;
  return null;
}
function splitField(q: GameRequest) {
  return q.split_by_player ? "presence" : splitDimension(q);
}

/** A display sort must carry the wire delta into the same row order.
 * The canonical result is left untouched for the card and its drill indices. */
export function differencesInOrder(
  r: GameResult,
  first: ResultRow | undefined,
) {
  const original = r.differences;
  const field = splitField(r.request);
  if (
    !original ||
    !field ||
    r.rows.length !== 2 ||
    first?.group?.[field] == null ||
    first.group[field] !== r.rows[1].group?.[field] ||
    first.group[field] === r.rows[0].group?.[field]
  )
    return original;
  return Object.fromEntries(
    Object.entries(original).map(([k, v]) => [
      k,
      v == null || v === 0 ? v : -v,
    ]),
  );
}

function verified(row: ResultRow, q: GameRequest, rate: boolean) {
  const { sample, evidence: e } = row;
  const key = q.analysis?.measures[0];
  const field = key ?? q.metric;
  const value = key ? row.values?.[key] : row.value;
  if (
    !Number.isFinite(value) ||
    !Number.isSafeInteger(sample.performances) ||
    sample.performances <= 0 ||
    (key && row.missing?.includes(key)) ||
    (e &&
      (!e.sample_complete ||
        !e.eligibility_complete ||
        !e.membership_complete ||
        e.uncertain_measures.length ||
        e.missing?.includes(field) ||
        e.value_ranges[field] ||
        e.rate_ranges?.[field]?.some(Boolean)))
  )
    return false;
  if (!rate || teamMean(q, row)) return true;
  if (!key && !q.split_by_player && q.calculation === "record") {
    const line = recordLine(sample.performances, sample.wins, sample.losses);
    return (
      !!line &&
      value === line.rate &&
      ((sample.numerator == null && sample.denominator == null) ||
        (sample.numerator === line.wins &&
          sample.denominator === sample.performances))
    );
  }
  const [made, attempts] = !key
    ? [sample.numerator, sample.denominator]
    : (row.rate_inputs?.[key] ?? []);
  const metric = key ? catalog[key]?.metric : q.metric;
  return verifiedRate(
    metric,
    typeof value === "number" ? value : null,
    [made, attempts],
    !key && advanced.has(q.metric),
  );
}

/** The wire delta always means source row 0 minus source row 1.
 * Establish both identities before any visual ordering or drill selection. */
export function splitDifference(r: GameResult) {
  const q = r.request;
  const [a, b] = r.rows;
  const field = splitField(q);
  // Only a teammate request can have directional intent. Ordinary dimensions
  // keep the original operand order, including when losses precede wins.
  const first = field === "presence" ? firstOperand(q) : undefined;
  const key = q.analysis?.measures[0] ?? "primary";
  const rate =
    key === "primary"
      ? q.calculation === "record" ||
        (["average", "rate"].includes(q.calculation) &&
          percentages.has(q.metric))
      : catalog[key]?.unit === "fraction";
  // Advanced percentages are already on a 0–100 scale.
  const fraction = rate && !advanced.has(q.metric);
  if (
    !field ||
    !validDirection(q) ||
    (field !== "presence" &&
      (q.split_difference ||
        q.period ||
        q.rank ||
        q.limit ||
        q.sequence ||
        q.matchup ||
        q.court_minutes ||
        (q.basis && q.basis !== "game") ||
        (!["average", "total", "rate", "record"].includes(q.calculation) &&
          !(key === "games" && q.calculation === "count") &&
          !((key === "wins" || key === "losses") && q.calculation === key)))) ||
    !r.generation ||
    !r.complete ||
    r.membership_complete === false ||
    r.rank_complete === false ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    r.display_complete === false ||
    r.context_only ||
    r.drill != null ||
    r.counterpart ||
    r.offset ||
    r.has_more ||
    r.rows.length !== 2 ||
    r.group_count !== 2 ||
    (q.analysis && q.analysis.measures.length !== 1) ||
    (q.analysis && key === "primary") ||
    ![a, b].every((row) => {
      const subject = q.subject === "team" ? row.team_id : row.player_id;
      const ids = q.subject === "team" ? q.team_ids : q.player_ids;
      return (
        ids?.length === 1 &&
        subject === ids[0] &&
        (row.group?.[q.subject ?? "player"] == null ||
          row.group[q.subject ?? "player"] === subject) &&
        (field === "presence"
          ? row.group?.presence === "with" || row.group?.presence === "without"
          : sides[field].includes(String(row.group?.[field]))) &&
        verified(row, q, rate)
      );
    }) ||
    a.group?.[field] === b.group?.[field]
  )
    return;
  const raw = r.differences?.[key];
  const rawValue = (row: ResultRow) =>
    key === "primary" ? row.value : row.values?.[key];
  const left = rawValue(a),
    right = rawValue(b);
  if (
    typeof raw !== "number" ||
    typeof left !== "number" ||
    typeof right !== "number" ||
    !verifiedChange(left, right, raw, "absolute")
  )
    return;
  const delta =
    raw === 0 ? 0 : !first || a.group?.presence === first ? raw : -raw;
  const amount = fraction ? delta * 100 : delta;
  if (!Number.isFinite(amount)) return;
  return { key, first, delta, amount, fraction, rate };
}
