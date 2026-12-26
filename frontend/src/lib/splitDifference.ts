import type { GameRequest, GameResult, ResultRow } from "../api/search";
import catalog from "../api/statLines.json";
import { validDirection } from "./answerLink";
import { percentages, advanced } from "./search";

export function firstOperand(q: GameRequest) {
  return q.split_difference === "without_minus_with" ? "without" : "with";
}
/** A display sort must carry the wire delta into the same row order.
 * The canonical result is left untouched for the card and its drill indices. */
export function differencesInOrder(
  r: GameResult,
  first: ResultRow | undefined,
) {
  const original = r.differences;
  if (
    !original ||
    !r.request.split_by_player ||
    r.rows.length !== 2 ||
    !first?.group?.presence ||
    first.group.presence !== r.rows[1].group?.presence ||
    first.group.presence === r.rows[0].group?.presence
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
  if (!rate) return true;
  const [made, attempts] = !key
    ? [sample.numerator, sample.denominator]
    : (row.rate_inputs?.[key] ?? []);
  return (
    Number.isFinite(made) &&
    typeof attempts === "number" &&
    Number.isFinite(attempts) &&
    attempts > 0
  );
}

/** The wire delta always means source row 0 minus source row 1.
 * Establish both identities before any visual ordering or drill selection. */
export function splitDifference(r: GameResult) {
  const q = r.request;
  const [a, b] = r.rows;
  const first = firstOperand(q);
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
    !q.split_by_player ||
    !validDirection(q) ||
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
        (row.group?.presence === "with" || row.group?.presence === "without") &&
        verified(row, q, rate)
      );
    }) ||
    a.group?.presence === b.group?.presence
  )
    return;
  const raw = r.differences?.[key];
  if (typeof raw !== "number" || !Number.isFinite(raw)) return;
  const delta = raw === 0 ? 0 : a.group?.presence === first ? raw : -raw;
  const amount = fraction ? delta * 100 : delta;
  if (!Number.isFinite(amount)) return;
  return { key, first, delta, amount, fraction, rate };
}
