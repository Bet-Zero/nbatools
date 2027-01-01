import { annotation } from "../../api/notes";
import type { StudyResult } from "../../api/study";
import { studyFields } from "./studyGames";
import type { Facts } from "./answer";
import { inGroup } from "./appearance";
import { validDate } from "../../lib/displayDates";
import { linkedScope, linkedConditions } from "./linkedScope";

// An opened stage of a bounded comparison still owns its own game
// count and uncertainty. Do not substitute the union of its parent's
// support or use these records to promote any part of the comparison.
export function sourceSample(a: Facts) {
  const {
    source: r,
    scope: q,
    rows: [x],
    subject,
  } = a;
  if (
    !("view" in r) ||
    r.request.stages.length !== 3 ||
    r.stages.length !== 3 ||
    r.group_count !== 1 ||
    !q ||
    !("kind" in q) ||
    q.name !== r.view ||
    q.window ||
    q.period ||
    q.minimums?.length ||
    q.having?.length ||
    !a.namedSamples ||
    a.purpose !== "single" ||
    a.by.join() !== subject ||
    !x ||
    !("keys" in x.row) ||
    !x.row.evidence?.membership_complete ||
    !x.row.evidence.eligibility_complete ||
    x.row.evidence.outcomes?.length ||
    !r.membership_complete ||
    !r.generation ||
    r.stages.some(
      (m) =>
        m.groups !== 1 ||
        !m.membership_complete ||
        m.rank_complete === false ||
        m.additional_possible_groups,
    ) ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    r.withheld?.length ||
    Object.values(r.unmatched ?? {}).some((items) => items.length)
  )
    return;
  const [first, second, match] = r.request.stages;
  if (
    first.kind !== "games" ||
    second.kind !== "games" ||
    match.kind !== "match" ||
    first.name === second.name ||
    match.left === match.right ||
    ![match.left, match.right].every(
      (n) => n === first.name || n === second.name,
    ) ||
    match.mode === "benchmark" ||
    match.rank ||
    match.having?.length ||
    match.on.join() !== subject
  )
    return;
  const left = linkedScope(first),
    right = linkedScope(second);
  if (
    !left ||
    !right ||
    left.side !== subject ||
    right.side !== subject ||
    left.id !== x.id ||
    right.id !== x.id
  )
    return;
  const m = r.stages.find((s) => s.name === q.name);
  const other = r.stages.find((s) => s.kind === "games" && s.name !== q.name);
  if (
    !m ||
    m.kind !== "games" ||
    m.keys.join() !== subject ||
    m.complete !== r.complete ||
    !other ||
    (m.complete && other.complete) ||
    !r.stages.some((s) => s.kind === "match" && s.name === match.name)
  )
    return;
  const row = x.row;
  const { values, evidence: e } = row;
  const count = values.games ?? e.value_ranges.games?.[0];
  const isExact =
    m.complete &&
    !m.excluded?.unresolved &&
    !e.uncertain_measures.length &&
    !Object.keys(e.value_ranges).length;
  const lo = values.first_date ?? e.value_ranges.first_date?.[0],
    hi = values.last_date ?? e.value_ranges.last_date?.[1];
  if (
    !validDate(lo) ||
    !validDate(hi) ||
    lo > hi ||
    (q.start_date && lo < q.start_date) ||
    (q.end_date && hi > q.end_date) ||
    typeof count !== "number" ||
    !Number.isSafeInteger(count) ||
    count <= 0 ||
    m.complete !== isExact
  )
    return;
  const accepts = (page: StudyResult) => {
    const p = page.support;
    return (
      !!p &&
      page.drill === 0 &&
      page.rows.length === 1 &&
      page.rows[0].keys === row.keys &&
      page.rows[0].values === row.values &&
      !p.scope &&
      !p.linked_groups &&
      !p.links.length &&
      p.count === count &&
      p.records.length > 0 &&
      p.records.length <= count &&
      new Set(p.records.map((s) => s.game?.game_id)).size ===
        p.records.length &&
      p.records.every((v, i) => {
        const g = v.game;
        return (
          v.stage === q.name &&
          !v.links?.length &&
          !v.action &&
          !v.rating &&
          !!g?.game_id &&
          inGroup(g, null, x.groups) &&
          g.stats?.season === q.season &&
          (subject === "team" ? g.team_abbr : g.player_name) ===
            row.labels[subject] &&
          !q.steps?.some(
            (s) =>
              ("wl" in s && s.wl !== g.wl) ||
              ("venue" in s && s.venue !== g.venue),
          ) &&
          validDate(g.game_date) &&
          g.game_date >= lo &&
          g.game_date <= hi &&
          (!i || g.game_date <= p.records[i - 1].game!.game_date)
        );
      })
    );
  };
  const p = r.support;
  if (
    !p ||
    !accepts(r) ||
    !Number.isSafeInteger(r.offset) ||
    r.offset < 0 ||
    r.offset >= count ||
    !Number.isSafeInteger(r.page_size) ||
    r.page_size < 1 ||
    p.records.length !== Math.min(count - r.offset, r.page_size) ||
    r.has_more !== r.offset + p.records.length < count
  )
    return;
  const filters = linkedConditions(left, right, first.period === second.period);
  const label = (v: typeof left) =>
    [
      first.season !== second.season && v.date,
      first.season_type !== second.season_type && v.stage,
      !filters.identical && filters.label(v),
      v.qualification,
    ]
      .filter(Boolean)
      .join(" · ");
  const names = new Map([
    [first.name, label(left)],
    [second.name, label(right)],
    [match.name, "Comparison"],
  ]);
  if (
    !names.get(first.name) ||
    !names.get(second.name) ||
    names.get(first.name) === names.get(second.name)
  )
    return;
  return {
    names,
    stage: q,
    fields: studyFields(q, a.measures).fields,
    accepts,
    isExact,
    label: names.get(q.name)!,
    meta: m,
    note: (text: string) => {
      const info = annotation(r, text);
      return (
        info?.key === other.name &&
        (info.code === "unresolved_stage" || info.code === "settled_stage")
      );
    },
  };
}
