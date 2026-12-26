import type { ColumnId, GameResult, ResultRow } from "../../api/search";
import { validDirection } from "../../lib/answerLink";
import { splitColumns, type Column } from "./boardColumns";
import {
  competition,
  splitConstraints,
  splitDimension,
  splitInfo,
  splitTitle,
} from "./split";

/** Order and focus are semantic. Density may only shorten the featured line. */
export function featured<T>(
  measures: readonly T[],
  paired: boolean,
  minimal = false,
) {
  const limit = measures.length > 3 && (paired || minimal) ? 2 : 3;
  return measures.slice(0, limit);
}

function verified(row: ResultRow, column: Column) {
  const { sample, evidence: e } = row;
  const key = column.key as ColumnId;
  if (
    !Number.isFinite(column.get(row)) ||
    !Number.isSafeInteger(sample.performances) ||
    sample.performances <= 0 ||
    row.missing?.includes(key) ||
    (e &&
      (!e.sample_complete ||
        !e.eligibility_complete ||
        !e.membership_complete ||
        e.uncertain_measures.length ||
        e.missing?.includes(key) ||
        e.value_ranges[key] ||
        e.rate_ranges?.[key]))
  )
    return false;
  if (!column.fraction) return true;
  const [made, attempts] =
    column.key === "primary"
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
function sourceGap(r: GameResult, c: Column, first: "with" | "without") {
  const q = r.request;
  const [a, b] = r.rows;
  if (
    !q.split_by_player ||
    !validDirection(q) ||
    !r.generation ||
    !r.complete ||
    r.membership_complete === false ||
    r.display_complete === false ||
    r.context_only ||
    r.drill != null ||
    r.counterpart ||
    r.offset ||
    r.has_more ||
    r.rows.length !== 2 ||
    r.group_count !== 2 ||
    (q.analysis && q.analysis.measures.length !== 1) ||
    c.key !== (q.analysis?.measures[0] ?? "primary") ||
    ![a, b].every((row) => {
      const subject = q.subject === "team" ? row.team_id : row.player_id;
      const ids = q.subject === "team" ? q.team_ids : q.player_ids;
      return (
        ids?.length === 1 &&
        subject === ids[0] &&
        (row.group?.[q.subject ?? "player"] == null ||
          row.group[q.subject ?? "player"] === subject) &&
        (row.group?.presence === "with" || row.group?.presence === "without") &&
        verified(row, c)
      );
    }) ||
    a.group?.presence === b.group?.presence
  )
    return;
  const raw = r.differences?.[c.key];
  if (typeof raw !== "number" || !Number.isFinite(raw)) return;
  const delta = a.group?.presence === first ? raw : -raw;
  const digits = c.title === "PPG" ? 1 : 2;
  const amount = Math.abs(delta) * (c.fraction ? 100 : 1);
  const small = amount > 0 && Number(amount.toFixed(digits)) === 0;
  const value = small
    ? (10 ** -digits).toFixed(digits)
    : q.calculation === "total" && Number.isInteger(amount)
      ? String(amount)
      : amount.toFixed(digits);
  const unit = c.fraction ? "percentage points" : c.title;
  const sign = delta < 0 ? "−" : "+";
  return {
    delta,
    small,
    value,
    unit,
    signed: delta === 0 ? "Tie" : sign + (small ? "<" : "") + value,
  };
}

export function planSplit(
  result: GameResult,
  family = "Compact",
  mine: string[] = [],
) {
  const q = result.request;
  const info = splitInfo(result);
  const dimension = splitDimension(q);
  const purpose = q.split_difference
    ? "difference"
    : q.split_by_player || dimension
      ? "compare"
      : "single";
  const { requested, columns } = splitColumns(result, family, mine);
  const first =
    q.split_difference === "without_minus_with" ? "without" : "with";
  const gap =
    purpose !== "single" && requested.length === 1
      ? sourceGap(result, requested[0], first)
      : undefined;
  // These are references to the original evidence and its canonical drill.
  const rows = q.split_by_player
    ? [...info.rows].sort(
        (a, b) =>
          Number(b.row.group?.presence === first) -
          Number(a.row.group?.presence === first),
      )
    : info.rows;
  const primary = purpose === "single" ? rows.slice(0, 1) : rows;
  const context = purpose === "single" ? rows.slice(1) : [];
  const label = (item: (typeof rows)[number]) =>
    context.includes(item) ? item.label + " (context)" : item.label;
  const notes = [
    ...new Set(
      rows
        .flatMap((x) => x.result.notes)
        .filter((n) => n !== "Regular season by default."),
    ),
  ];
  const constraints = splitConstraints(result);
  const standalone = [
    info.player,
    splitTitle(q),
    competition(q),
    info.outcome !== "games" && info.outcome,
    info.selected + " " + info.name,
    constraints,
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    ...info,
    rows,
    primary,
    context,
    label,
    purpose,
    first,
    gap,
    dimension,
    requested,
    columns,
    notes,
    constraints,
    standalone,
    competition: competition(q),
    request: q,
  };
}
export type SplitPlan = ReturnType<typeof planSplit>;
