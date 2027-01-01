import { sameFields } from "../../api/sameFields";
import { periodsFor } from "./appearance";
import { attemptField } from "../../lib/statLines";
import { countData } from "../../lib/collection";
import type { SearchResult } from "../../api/study";
import { finalCount } from "./outcome";
import { tiedCutoff } from "../../lib/statLines";
import { matchupStat } from "../../lib/search";
import { scoreField } from "../../lib/scoreField";

import { teamSubject } from "../../lib/studyTeams";
import type { Measure } from "./answerMeasures";
import { placement, ordinalLabel, plural } from "../../lib/resultDisplay";
import type { Facts, Sample, Scope } from "./answer";

export function rankedUnit(m: Measure) {
  return m.basis === "total" && !m.derived
    ? (scoreField(m.metric) ?? matchupStat(m.metric))
    : m.label;
}

// The sort on a table (or on a selected log) is independent of the ranking.
export function rankIntent(
  q:
    | Scope
    | import("../../api/study").SummaryStage
    | import("../../api/study").RatingStage
    | import("../../api/study").MatchStage
    | undefined,
  measures: readonly Measure[],
  completeField?: number,
) {
  if (!q?.rank) return;
  const game = "calculation" in q,
    order = game ? q.rank : q.rank.order;
  const key = game ? (q.analysis?.rank_by ?? measures[0]?.key) : q.rank.column;
  const measure = measures.find((c) => c.key === key);
  if (!measure || (order !== "asc" && order !== "desc")) return;
  const within = (game ? q.analysis?.within : q.rank.within) ?? [];
  const top = game ? (q.analysis?.top ?? q.limit) : q.rank.top;
  const cutoff =
    top != null && Number.isSafeInteger(top) && top > 0 ? top : undefined;
  const includeTies =
    !game || q.include_ties === true || q.analysis?.top != null || !cutoff;
  const games = measure.metric === "games";
  const direction = order === "asc" ? "Lowest" : "Highest";
  const winning = measure.basis === "record" || measure.outcome === "win_pct";
  const title =
    games || finalCount(measure)
      ? (order === "asc" ? "Fewest " : "Most ") +
        (games ? "games" : measure.label.toLowerCase())
      : direction +
        " " +
        (winning
          ? "period" in q && q.period
            ? "final win percentage"
            : "win percentage"
          : measure.label);
  const limit = cutoff
    ? includeTies
      ? tiedCutoff(cutoff)
      : completeField != null && completeField < cutoff
        ? (order === "desc" ? "Top " : "Lowest ") +
          cutoff +
          " requested · " +
          plural(completeField, "result")
        : (order === "desc" ? "Top " : "Lowest ") +
          cutoff +
          " · A tie for " +
          ordinalLabel(cutoff) +
          " may extend beyond the list"
    : "";
  return {
    order,
    key,
    measure,
    within,
    cutoff,
    focused: !game && q.rank.focus_id != null,
    includeTies,
    direction,
    title,
    winning,
    limit,
  };
}

export function intervalDirection(
  measure: Measure,
  order: "asc" | "desc",
  interval: "month" | "season",
) {
  const total = measure.metric === "games" || measure.basis === "total";
  const high = order === "desc";
  const direction = total
    ? high
      ? "Most"
      : "Fewest"
    : high
      ? "Highest"
      : "Lowest";
  return direction + " in a " + interval;
}

// A selected log can legitimately omit earlier competitors. Use only
// group identities and a directory verified for the same generation.
export function selectedField(a: Facts) {
  const named = a.identities?.[a.subject === "player" ? "players" : "teams"];
  const field = a.ids.map((id) => {
    const names = new Set(
      a.rows
        .filter((x) => x.id === id)
        .map((x) => x.name)
        .filter(Boolean),
    );
    if (names.size > 1) return;
    const entries = named?.filter((x) => x.id === id);
    const label = names.size
      ? [...names][0]
      : entries?.length === 1
        ? entries[0].name
        : undefined;
    return a.subject === "team" && a.scope && label
      ? teamSubject(id, label, a.scope)
      : label;
  });
  if (field.every((n): n is string => !!n)) {
    return field.length === 1
      ? field[0] + " only"
      : (a.rankingBy?.within[0] === a.subject ? "For " : "Among ") +
          new Intl.ListFormat("en").format(field);
  }
  if (a.source.drill == null) return;
  return (
    "Among " +
    plural(field.length, "selected " + a.subject) +
    " · " +
    plural(field.filter((n) => !n).length, "name") +
    " unavailable"
  );
}

export type Position = { x: Sample } & ReturnType<typeof placement>;

export function standing(source: SearchResult, x: Sample): Position {
  const e = x.row.evidence;
  const place =
    !("view" in source) && "sample" in x.row
      ? placement(source, x.row)
      : {
          position: e?.verified_rank ?? null,
          tied: e?.verified_tied ?? 1,
          certain: e?.position_complete === true,
          tiesCertain: e?.ties_complete === true && e.verified_tied != null,
        };
  return { x, ...place };
}

// Stat-line rows publish rank and tied together. While the tie count
// remains open they withhold both, even when the evidence proves a place.
// Study rows publish the place separately. Neither can contradict its proof.
export function placementAgrees(
  row: Sample["row"],
  position: number,
  tied: number,
) {
  const e = row.evidence;
  if (!e || e.verified_rank !== position || e.verified_tied !== tied)
    return false;
  const withheld =
    "sample" in row &&
    row.values != null &&
    row.rank === null &&
    row.tied === null &&
    e.ties_complete === false &&
    e.eligibility_complete &&
    e.membership_complete;
  return (
    (row.rank === position ||
      (row.rank == null && (!e.position_complete || withheld))) &&
    (row.tied === tied || (row.tied == null && !e.ties_complete))
  );
}

// Bind each place to its source row. A later page, drill or client sort
// must never inherit the position of another row at the same index.
export function standingsFor(
  source: SearchResult,
  rows: Sample[],
  locate: (row: Sample["row"]) => Sample | undefined,
) {
  const entries = new Map<Sample["row"], Position>();
  for (const x of rows) {
    if (entries.has(x.row)) return;
    entries.set(x.row, standing(source, x));
  }
  function get(row: Sample["row"]) {
    const original = locate(row)?.row;
    if (
      original &&
      row.rank === original.rank &&
      row.tied === original.tied &&
      row.evidence === original.evidence
    )
      return entries.get(original);
  }
  return {
    size: entries.size,
    values: () => entries.values(),
    get,
    has: (row: Sample["row"]) => !!get(row),
  };
}

// A missing figure cannot certify a win or erase a contradiction. Keep
// competition ranks and tie sizes independent of the availability of values.
// Each visible tie must have a common possible value, strictly below the
// preceding position in scoring order (strictly above for ascending order).
type Place = Pick<Position, "position" | "tied">;
type Score = { raw?: number | null; range?: readonly (number | null)[] };
export function orderedPlaces<T extends Place>(
  rows: T[],
  order: "asc" | "desc",
  more: boolean,
  read: (p: T) => Score,
  sparse = false,
) {
  let ceiling = Infinity;
  for (let start = 0; start < rows.length; ) {
    const { position, tied } = rows[start];
    if (
      !sparse &&
      (!Number.isSafeInteger(tied) ||
        tied < 1 ||
        position !== start + 1 ||
        (!more && start + tied > rows.length))
    )
      return false;
    let low = -Infinity,
      high = Infinity;
    let end = start;
    for (; end < rows.length && rows[end].position === position; end++) {
      if (!sparse && rows[end].tied !== tied) return false;
      const { raw, range } = read(rows[end]);
      if (raw == null && !range) continue;
      const l = raw ?? range?.[0],
        h = raw ?? range?.[1];
      if (
        l == null ||
        h == null ||
        !Number.isFinite(l) ||
        !Number.isFinite(h) ||
        l > h
      )
        return false;
      low = Math.max(low, order === "asc" ? -h : l);
      high = Math.min(high, order === "asc" ? -l : h);
    }
    if (low > high || low >= ceiling) return false;
    ceiling = Math.min(ceiling, high);
    if (!sparse && end !== Math.min(start + tied, rows.length)) return false;
    start = end;
  }
  return true;
}
export function competition(
  rows: Position[],
  rank: NonNullable<Facts["rankingBy"]>,
  more = false,
) {
  return orderedPlaces(rows, rank.order, more, (p) => p.x.values[rank.key]);
}

// Qualification can precede a split. Only test a minimum against a
// visible row if it covers exactly the group the engine qualified.
export function meetsMinimums(a: Facts, s: Sample) {
  const measure = a.rankingBy!.measure,
    v = s.values[measure.key];
  const attempts = attemptField(measure.metric);
  const e = s.row.evidence;
  if (a.groupedFloors) return true;
  return a.floors.every((f) => {
    if (
      f.by.length !== a.by.length ||
      f.by.some((k) => !(k in s.groups) && !a.by.some((key) => key === k))
    )
      return true;
    const sample =
      f.stat === "games"
        ? (e?.value_ranges.games?.[1] ?? s.games)
        : attempts && attempts === f.stat
          ? (e?.rate_ranges?.[measure.key]?.[1]?.[1] ?? v.inputs?.[1])
          : undefined;
    return (
      sample == null || (typeof sample === "number" && sample >= f.minimum)
    );
  });
}
function sortedPeers(a: Facts, additional: Position[] = []) {
  const peers = new Map<string, Position[]>();
  const rank = a.rankingBy!;
  for (const p of [...a.standings!.values(), ...additional]) {
    const { x, position } = p;
    if (!position) continue;
    // Older summaries can report a leader per pool without returning
    // their pool identifiers. Never compare numbers across those pools.
    if (rank.within.some((k) => x.groups[k] == null)) continue;
    const key = JSON.stringify(rank.within.map((k) => x.groups[k]));
    const list = peers.get(key) ?? [];
    list.push(p);
    peers.set(key, list);
  }
  return [...peers.values()].map((list) =>
    list.sort((x, y) => x.position! - y.position!),
  );
}

// The same first-place row can occur on a page and in its leader
// summary. Compare by group, never by offset, displayed label or score.
function inconsistentSummary(a: Facts, leaders: Position[]) {
  const { key, within } = a.rankingBy!;
  const identity = (x: Sample) =>
    JSON.stringify(
      Object.keys(x.groups)
        .sort()
        .map((k) => [k, x.groups[k]]),
    );
  const visible = new Map(a.rows.map((x) => [identity(x), x]));
  const seen = new Set<string>();
  const group = (x: Sample) => JSON.stringify(within.map((k) => x.groups[k]));
  const pools = new Map<string, number>();
  for (const { x } of leaders) {
    const row = x.row,
      e = row.evidence,
      id = identity(x);
    const match = visible.get(id);
    if (
      seen.has(id) ||
      row.drill_index != null ||
      (row.rank != null && row.rank !== 1) ||
      (e?.verified_rank !== undefined && e.verified_rank !== 1) ||
      (row.tied != null &&
        e?.verified_tied !== undefined &&
        row.tied !== e.verified_tied) ||
      (a.source.complete &&
        (e?.position_complete === false ||
          e?.ties_complete === false ||
          e?.eligibility_complete === false ||
          e?.membership_complete === false ||
          e?.uncertain_measures.includes(key))) ||
      ("keys" in row &&
        row.keys[a.subject] != null &&
        !String(row.labels[a.subject] ?? "").trim()) ||
      (match &&
        // Sorting adds a drill index to the page copy only. Everything
        // else (including the operands, bounds and club) must agree.
        (!sameFields(
          { ...match.row, drill_index: null },
          { ...row, drill_index: null },
        ) ||
          match.values[key]?.raw !== x.values[key]?.raw))
    )
      return true;
    seen.add(id);
    pools.set(group(x), (pools.get(group(x)) ?? 0) + 1);
  }
  // Per-pool summaries are all-or-nothing. A global summary can instead
  // contain the first two members of a much larger tie.
  if (within.length && a.source.complete) {
    if (
      a.rows.some(
        (x) =>
          !pools.has(group(x)) || (x.row.rank === 1 && !seen.has(identity(x))),
      )
    )
      return true;
    if (leaders.some(({ x }) => x.row.tied !== pools.get(group(x))))
      return true;
  }
  return false;
}

// The response carries at most the first two joint leaders on a later
// or reordered page. They have no local drill index. This establishes
// only the opening sample, not its certainty or the order of this page.
export function openingSummary(a: Facts) {
  const { source: r, leaders, rankingBy: rank } = a;
  if (
    !("view" in r) ||
    !leaders?.length ||
    !rank ||
    rank.within.length ||
    !a.uniqueDrills ||
    (!r.offset && !r.order_by) ||
    r.drill != null ||
    r.support ||
    ![r.offset, r.page_size, r.group_count].every(Number.isSafeInteger) ||
    r.offset < 0 ||
    r.page_size < 1 ||
    r.offset >= r.group_count ||
    r.rows.length !== Math.min(r.page_size, r.group_count - r.offset) ||
    r.has_more !== r.offset + r.rows.length < r.group_count
  )
    return;
  const tied = leaders[0].tied;
  if (
    leaders.length !== Math.min(2, tied) ||
    leaders.some((p) => p.position !== 1 || p.tied !== tied)
  )
    return;
  return leaders;
}
export function pageLeaders(a: Facts) {
  const c = a.rankingBy?.measure;
  if (
    !c ||
    !a.uniqueDrills ||
    !a.source.rank_complete ||
    !a.source.membership_complete
  )
    return;
  return !a.whole &&
    a.generation &&
    a.complete &&
    a.leaders?.every(
      (p) =>
        p.position === 1 &&
        p.certain &&
        p.tiesCertain &&
        p.tied === p.x.row.tied &&
        p.x.row.rank === 1 &&
        p.x.certain &&
        p.x.values[c.key] &&
        !p.x.values[c.key].uncertain &&
        p.tied <= a.source.group_count &&
        Number.isSafeInteger(p.tied) &&
        p.tied > 0 &&
        Number.isFinite(p.x.values[c.key].raw) &&
        meetsMinimums(a, p.x),
    )
    ? a.leaders
    : undefined;
}

// A filtered page can skip ranks and split ties. It cannot reverse
// two established places in the same pool. This is a veto, never
// proof of a winner or a reason to reinterpret a provisional score.
export function contradictoryOrder(a: Facts) {
  const rank = a.rankingBy;
  if (!rank || !a.standings) return false;
  if (a.leaders && inconsistentSummary(a, a.leaders)) return true;
  // Only an unsliced, unpartitioned field and a known number of possible
  // entrants can put an upper bound on all reported positions. A page or
  // a top-N result alone says nothing about the size of the competition.
  const n = a.coverage.additional;
  const limit =
    !rank.cutoff && !rank.focused && !rank.within.length && n != null
      ? a.source.group_count + n
      : undefined;
  for (const { x, position } of [
    ...a.standings.values(),
    ...(a.leaders ?? []),
  ]) {
    const e = x.row.evidence;
    if (e?.rank_range) {
      const [lo, hi] = e.rank_range;
      if (
        e.rank_range.length !== 2 ||
        !Number.isSafeInteger(lo) ||
        !Number.isSafeInteger(hi) ||
        lo < 1 ||
        lo > hi ||
        (e.position_complete && lo !== hi) ||
        (limit != null && hi > limit) ||
        (e.verified_rank != null &&
          (e.verified_rank < lo || e.verified_rank > hi))
      )
        return true;
    }
    if (
      a.shooting &&
      position &&
      (a.shooting.conflicts(x) || (x.certain && !meetsMinimums(a, x)))
    )
      return true;
  }
  if (!a.leaders && a.standings.size < 2) return false;
  return sortedPeers(a, a.leaders).some(
    (list) =>
      list.length > 1 &&
      !orderedPlaces(
        list,
        rank.order,
        true,
        ({ x }) => {
          const v = x.values[rank.key];
          if (!v) return {};
          return v.uncertain ? { range: v.range } : v;
        },
        true,
      ),
  );
}

// Older payloads may lack a key, date or drill needed by the richer
// layouts. The simpler view must still respect all visible rank evidence.
export function consistentOpening(a: Facts) {
  const { standings, rankingBy: rank, source: r } = a;
  if (!rank || r.drill != null || r.offset || !standings) return true;
  for (const p of standings.values()) {
    const { x, position, tied } = p;
    if (rank.within.length) {
      const e = x.row.evidence;
      if (
        e &&
        ((x.row.rank != null && e.verified_rank !== x.row.rank) ||
          (x.row.tied != null && e.verified_tied !== x.row.tied))
      )
        return false;
      if (
        rank.within.includes("period") &&
        !periodsFor(a.period)?.includes(String(x.groups.period))
      )
        return false;
    }
    if (!position) continue;
    const { row } = x;
    if (
      (row.rank != null && row.rank !== position) ||
      (row.tied != null && row.tied !== tied) ||
      position + tied - 1 > r.group_count ||
      !meetsMinimums(a, x)
    )
      return false;
  }
  return sortedPeers(a).every((list) => {
    return (
      list[0].position !== 1 ||
      competition(list, rank, r.has_more || !rank.includeTies)
    );
  });
}
// A top five can contain seven entries. Explain the size of the tie
// at the boundary, not just how many entries were added. Never infer
// count or position from a displayed value, page or client sort.
export function cutoffGroup(
  a: Facts,
  sorted: Sample[],
  noun: string,
  secureLead = false,
) {
  const { source: r, rankingBy: rank } = a;
  const top = rank?.cutoff;
  // A first page can stop inside the final tie. Only the engine's
  // verified position and full tied count can establish that boundary.
  const prefix =
    !r.offset &&
    r.has_more &&
    r.page_size === sorted.length &&
    sorted.length < r.group_count;
  // A literal row limit may stop halfway through a tie. Require the
  // complete returned prefix and the actual tied count in that case.
  const limited =
    !!rank &&
    top != null &&
    !rank.includeTies &&
    !r.has_more &&
    top === sorted.length &&
    firstPage(a, sorted.length);
  // On a partially known field a literal limit can be named only
  // when every returned place and every tie is established below.
  const provenPrefix = secureLead && limited;
  if (
    top === 1 &&
    provenPrefix &&
    a.uniqueDrills &&
    r.drill == null &&
    sorted[0].row.evidence?.ties_complete
  )
    return "First result";
  if (
    !top ||
    top === 1 ||
    (!rank.includeTies && !limited) ||
    rank.within.length ||
    (!a.whole && !prefix && !limited) ||
    // The field can be open below a certified cutoff. Retain the
    // wider warning and require exact places, ties and values below.
    (!provenPrefix &&
      (((!a.complete || a.coverage.excluded) && !a.confirmed) ||
        !r.complete)) ||
    !a.uniqueDrills ||
    r.drill != null ||
    !Number.isSafeInteger(r.group_count) ||
    sorted.length !== a.rows.length ||
    !sorted.length ||
    r.group_count <= top ||
    ("extra_ties" in r &&
      r.extra_ties != null &&
      r.extra_ties !== r.group_count - top)
  )
    return;
  const entries: Position[] = [];
  for (const x of sorted) {
    const standing = a.standings?.get(x.row);
    if (!standing) return;
    entries.push(standing);
  }
  const { position, tied } = entries.at(-1)!;
  if (
    !position ||
    position > top ||
    entries.some(({ x, position, tied, certain, tiesCertain }) => {
      const v = x.values[rank.key];
      return (
        !certain ||
        !tiesCertain ||
        ((prefix || provenPrefix) &&
          (x.row.evidence?.position_complete !== true ||
            x.row.evidence.ties_complete !== true ||
            x.row.evidence.verified_rank !== position ||
            x.row.evidence.verified_tied !== tied)) ||
        position !== x.row.rank ||
        tied !== x.row.tied ||
        !Number.isSafeInteger(tied) ||
        tied < 1 ||
        !x.certain ||
        v?.uncertain ||
        !Number.isFinite(v?.raw)
      );
    }) ||
    !competition(entries, rank, prefix || limited)
  )
    return;
  const lead =
    (rank.order === "desc" ? "Top " : "Lowest ") +
    (noun === "streak" || noun === "stretch" ? plural(top, noun) : top);
  const label = lead + " · ";
  const end = position + tied - 1;
  if (limited) {
    if (end > r.group_count) return;
    if (end === top) return lead;
    return (
      label +
      (top - position + 1) +
      " of " +
      tied +
      " tied for " +
      ordinalLabel(position) +
      " included in table"
    );
  }
  // Before the boundary we know the complete result count but cannot
  // identify the cut position or how many entries share it.
  if (
    prefix &&
    end < top &&
    r.rank_complete === true &&
    r.membership_complete === true
  )
    return label + plural(r.group_count, noun) + " including ties";
  if (position > 1 && tied > 1 && end === r.group_count)
    return (
      (a.by.includes("game")
        ? (rank.order === "desc" ? "Top " : "Lowest ") +
          top +
          " with ties (" +
          plural(r.group_count, "result") +
          ") · "
        : label) +
      plural(tied, noun) +
      " tied for " +
      ordinalLabel(position)
    );
}

// A limit without cutoff ties may end the response before the last
// underlying group. The verified opening order survives a UI sort.
export function firstPage(a: Facts, shown: number) {
  const r = a.source,
    { count, total } = countData(r);
  return (
    !r.offset &&
    Number.isSafeInteger(total) &&
    total > 0 &&
    count === shown &&
    (r.has_more ? count === r.page_size && count < total : count === total)
  );
}

// A partially visible last tie should not appear to exclude the rest.
export function rankChart(
  sorted: Sample[],
  key: string,
  label: (s: Sample) => string,
  hasBothSamples = false,
) {
  const graph = sorted.filter((s) => s.row.rank! <= 10);
  const last = graph.at(-1);
  if (
    last &&
    graph.filter((p) => p.row.rank === last.row.rank).length !== last.row.tied
  )
    graph.splice(graph.findIndex((p) => p.row.rank === last.row.rank));
  if (
    graph.length <= 1 ||
    graph.length > 16 ||
    !graph.every(
      (s) =>
        s.certain && !s.values[key].uncertain && (s.games || hasBothSamples),
    )
  )
    return;
  return graph.map((s) => ({ x: s, label: "#" + s.row.rank + " " + label(s) }));
}

// The first page can end inside a tie. A verified tie size describes
// the full set. It does not supply identities or credits for unseen rows.
export function continuedFirst(a: Facts, order = openingOrder(a)) {
  const r = a.source;
  return (
    !!order &&
    r.has_more &&
    r.rank_complete === true &&
    r.membership_complete === true &&
    a.complete &&
    a.rankingBy?.includeTies &&
    order.tied > order.leaders.length &&
    order.leaders.length === order.sorted.length &&
    order.leaders.every(
      ({ row }) =>
        row.evidence?.position_complete === true &&
        row.evidence.ties_complete === true &&
        row.evidence.verified_rank === 1 &&
        row.evidence.verified_tied === order.tied,
    )
  );
}

// A chronological run, an improvement or an aggregate can carry a
// reported place even when no complete population can be established.
// Validate the order and tie sets independently of any winner claim.
export function openingPositions(a: Facts, unranked?: ReadonlySet<Sample>) {
  const { standings, rankingBy: rank, source: r } = a;
  if (
    !rank ||
    !standings ||
    !standings.size ||
    !a.generation ||
    !a.uniqueDrills ||
    r.drill != null ||
    !firstPage(a, standings.size)
  )
    return;
  const positions = [...standings.values()]
    .filter((p) => !unranked?.has(p.x))
    .sort((x, y) => x.position! - y.position!);
  if (
    !positions.length ||
    positions.some(({ x, position, tied, certain, tiesCertain }) => {
      const v = x.values[rank.key];
      return (
        !v ||
        ((v.uncertain || !Number.isFinite(v.raw)) &&
          !(
            a.outputs?.changes?.bounded &&
            v.uncertain &&
            v.range &&
            v.raw === null
          )) ||
        (a.outputs?.changes && (!certain || !tiesCertain)) ||
        !position ||
        position < 1 ||
        !Number.isSafeInteger(position) ||
        tied < 1 ||
        !Number.isSafeInteger(tied) ||
        (rank.cutoff != null && position > rank.cutoff) ||
        position !== x.row.rank ||
        tied !== x.row.tied ||
        position + tied - 1 > r.group_count ||
        (a.complete && (!certain || !tiesCertain))
      );
    })
  )
    return;
  return positions;
}
export function openingOrder(a: Facts, unranked?: ReadonlySet<Sample>) {
  const rank = a.rankingBy;
  if (!rank || rank.within.length) return;
  const positions = openingPositions(a, unranked);
  if (
    !positions ||
    !competition(positions, rank, a.source.has_more || !rank.includeTies)
  )
    return;
  const sorted = positions.map((p) => p.x);
  return {
    sorted,
    tied: positions[0].tied,
    leaders: sorted.filter((x) => x.row.rank === 1),
  };
}
