import { inGroup } from "./appearance";
import { dateSpan, validDate as date } from "../../lib/displayDates";
import { outcomeLabels } from "../../lib/studyDisplay";
import { plural } from "../../lib/resultDisplay";
import type { Facts } from "./answer";

function count(v: unknown): v is number {
  return typeof v === "number" && Number.isSafeInteger(v) && v > 0;
}

// A result can have an invariant credit but an uncertain game count, or
// vice versa. Only enumerate combinations returned together on the wire.
// The primary table and the graphic retain those same pairings.
export function sampleHistories(a: Facts) {
  const {
    rows: [x],
    source: r,
    measures,
    scope: s,
  } = a;
  const w = x?.windowRule;
  if (
    !("view" in r) ||
    !w ||
    !s ||
    !("kind" in s) ||
    !s.window ||
    a.purpose !== "single" ||
    a.rows.length !== 1 ||
    w.unit !== "appearance" ||
    a.by.length !== 1 ||
    a.by[0] !== a.subject ||
    s.opposed ||
    s.member ||
    s.boundary ||
    // Keep the dedicated first-N threshold story and its paired log.
    (w.mode === "first" && s.steps?.length && !w.age && !w.after.length) ||
    !x ||
    !("keys" in x.row) ||
    !a.generation ||
    a.complete ||
    measures.some((m) => m.basis !== "average" && m.basis !== "total")
  )
    return;
  const { values, evidence: e } = x.row;
  const items = e.outcomes;
  if (!items || items.length < 2 || items.length > 4) return;
  const keys = new Set([
    "first_date",
    "last_date",
    "games",
    "slots",
    ...measures.map((m) => m.key),
  ]);
  const vary = new Set(e.uncertain_measures);
  if (
    !vary.size ||
    items.some(
      (h) =>
        Object.keys(h).length !== vary.size ||
        Object.keys(h).some((k) => !vary.has(k)),
    ) ||
    Object.keys(e.value_ranges).some((k) => !vary.has(k))
  )
    return;
  for (const k of vary) {
    if (!keys.has(k)) return;
    const limits = e.value_ranges[k];
    if (!limits || limits.length !== 2) return;
    const series = items.map((h) => h[k]);
    if (k === "first_date" || k === "last_date") {
      if (!series.every(date)) return;
      series.sort();
      if (series[0] !== limits[0] || series.at(-1) !== limits[1]) return;
    } else {
      if (
        !series.every(
          (v): v is number => typeof v === "number" && Number.isFinite(v),
        ) ||
        Math.min(...series) !== limits[0] ||
        Math.max(...series) !== limits[1]
      )
        return;
    }
  }
  const changing = measures.filter((c) => vary.has(c.key));
  const columns = changing.map((c) => ({
    label: c.label,
    values: outcomeLabels(
      items.map((o) => Number(o[c.key])),
      c.key,
      false,
    ),
  }));
  const lines: string[] = [];
  let linkedPage = false;
  let sameCount = true;
  const page = r.support;
  // A scoped log can show one alternative without proving it is the
  // only one. Every record must be compatible with the SAME possibility.
  if (page || r.drill != null) {
    if (
      !page?.scope ||
      !page.scope.trim() ||
      r.drill !== 0 ||
      r.group_count !== 1 ||
      page.links.length ||
      page.linked_groups ||
      !count(page.count) ||
      !count(r.page_size) ||
      !Number.isSafeInteger(r.offset) ||
      r.offset < 0 ||
      r.offset >= page.count ||
      page.records.length !== Math.min(r.page_size, page.count - r.offset) ||
      r.has_more !== r.offset + page.records.length < page.count ||
      new Set(page.records.map((t) => t.game?.game_id)).size !==
        page.records.length ||
      page.records.some(
        (t) =>
          t.stage !== r.view ||
          !t.game ||
          t.links?.length ||
          t.action ||
          t.rating ||
          !inGroup(t.game, null, x.groups) ||
          !date(t.game.game_date) ||
          !t.game.stats?.season ||
          t.game.stats.season < s.season ||
          t.game.stats.season > (s.end_season ?? s.season),
      )
    )
      return;
  }
  for (const [i, o] of items.entries()) {
    const {
      games,
      slots,
      first_date: start,
      last_date: end,
    } = { ...values, ...o };
    if (
      !date(start) ||
      !date(end) ||
      start > end ||
      !count(games) ||
      !count(slots) ||
      slots > w.size ||
      games > slots ||
      (!w.after.length && !w.age && games !== slots)
    )
      return;
    if (
      page &&
      games === page.count &&
      page.records.every(
        ({ game: g }) => g && g.game_date >= start && g.game_date <= end,
      )
    )
      linkedPage = true;
    if (games !== slots) sameCount = false;
    lines.push(
      [
        vary.has("games") && plural(games, "game"),
        vary.has("slots") &&
          games !== slots &&
          plural(slots, "appearance") + " examined",
        ...columns.map((m) => m.values[i] + " " + m.label),
        dateSpan(start, end),
      ]
        .filter(Boolean)
        .join(" · "),
    );
  }
  if (new Set(lines).size !== lines.length) return;
  if (page && !linkedPage) return;
  const note =
    page?.scope_kind === "possible_history"
      ? "This log shows one possible history. It leaves out disputed appearances."
      : page?.scope;
  const grouped = new Set([...vary, "first_date", "last_date"]);
  if (sameCount) grouped.add("slots");
  return { rule: w, lines, note, grouped, unchanged: !changing.length };
}
