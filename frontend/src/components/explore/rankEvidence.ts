import { countMatches, finalCount } from "./outcome";
import { outcomeRange } from "../../lib/studyDisplay";
import { tagged } from "../../api/notes";
import { confirmedFirst } from "./groupFinding";
import {
  firstPage,
  competition,
  placementAgrees,
  meetsMinimums,
  openingSummary,
} from "./rankIntent";
import { groupCredits } from "./rankInterval";
import { sampleCategory } from "./groupAxes";
import type { Facts, Sample } from "./answer";
import {
  verifiedShots,
  shot,
  variableVolume,
  plausibleShots,
} from "./linePhrase";

export function rankedRange(
  c: Facts["measures"][number],
  range: readonly [number, number],
) {
  return outcomeRange(
    [...range],
    c.key === "primary" && c.basis === "average" ? "avg_" + c.metric : c.key,
    c.basis === "fraction",
    c.metric,
  );
}
// Only the sorting column can prove a position. Check each other
// requested reading independently, without borrowing that proof.
function coherent(v: Sample["values"][string]) {
  const { range, raw } = v;
  return (
    !v.missing &&
    !v.noAttempts &&
    (range
      ? v.uncertain &&
        range.length === 2 &&
        range.every(Number.isFinite) &&
        range[0] < range[1] &&
        (raw == null || (raw >= range[0] && raw <= range[1]))
      : Number.isFinite(raw))
  );
}

// On the original record contract the sortable scalar is wins / team
// games. Verify the underlying score before using the fraction, including
// any independent limits on wins and losses. Do not promote a provisional
// W–L line just because its fraction is fixed.
function scoreProof(x: Sample) {
  const row = x.row;
  if (!("sample" in row) || !row.evidence) return false;
  const { sample: s, evidence: e } = row;
  const { wins: w, losses: l, team_games: n } = s;
  const [made, total] = e.rate_ranges?.win_pct ?? [];
  const range = e.value_ranges;
  if (
    w == null ||
    l == null ||
    !n ||
    n !== x.games ||
    w + l !== n ||
    !Number.isSafeInteger(l) ||
    !verifiedShots([w, n], x.values.primary.raw) ||
    (row.answer_value != null && row.answer_value !== row.value) ||
    (e.uncertain_measures.includes("win_pct") && !x.values.primary.range) ||
    e.missing?.some((k) => k === "win_pct" || k === "wins" || k === "losses") ||
    [w, l].some((v, i) => {
      const k = i ? "losses" : "wins",
        b = range[k];
      return (
        e.uncertain_measures.includes(k) !== !!b ||
        (b &&
          (!b.every(Number.isSafeInteger) ||
            b[0] !== v ||
            b[1] <= v ||
            !total ||
            b[1] > total[1]))
      );
    })
  )
    return false;
  if (!total) return !made && !range.wins && !range.losses;
  return (
    total.length === 2 &&
    total.every(Number.isSafeInteger) &&
    total[0] === n &&
    (range.wins?.[1] ?? w) + (range.losses?.[1] ?? l) >= total[1] &&
    total[1] > n &&
    (range.wins ? made?.every((v, i) => v === range.wins![i]) : !made) &&
    (range.games == null || total.every((b, i) => range.games![i] === b))
  );
}
function exposure(a: Facts, x: Sample, record: boolean) {
  const ev = x.row.evidence!;
  const games =
    ev.value_ranges.games ??
    (record ? ev.rate_ranges?.win_pct?.[1] : undefined);
  const lower = games?.[0] ?? x.games;
  if (
    lower == null &&
    !games &&
    ev.uncertain_measures.includes("games") &&
    ev.eligibility_complete &&
    ev.membership_complete &&
    "keys" in x.row &&
    x.row.values.games == null
  )
    return { lower: undefined, games: undefined };
  if (
    typeof lower !== "number" ||
    !Number.isSafeInteger(lower) ||
    lower < 1 ||
    (games &&
      ((!record && !ev.uncertain_measures.includes("games")) ||
        games.length !== 2 ||
        typeof games[1] !== "number" ||
        !Number.isSafeInteger(games[1]) ||
        games[1] <= lower)) ||
    ("sample" in x.row && x.row.sample.games !== x.games) ||
    a.having.some(
      (t) =>
        typeof t.value !== "number" ||
        (t.op === "ge" ? lower < t.value : lower <= t.value),
    ) ||
    a.floors.some(
      (f) =>
        f.stat === "games" && f.by.length === a.by.length && lower < f.minimum,
    )
  )
    return;
  return { lower, games };
}

// A bounded count of wins or losses can still have a verified order.
// Check each supplied interval against appearances, without using the
// marginal ranges to manufacture a percentage or a final record.
function possibleCount(x: Sample, c: Facts["measures"][number]) {
  const row = x.row,
    v = x.values[c.key];
  if (
    !("keys" in row) ||
    !v.range ||
    !coherent(v) ||
    !row.evidence.eligibility_complete
  )
    return false;
  const e = row.evidence,
    games = e.value_ranges.games;
  if (
    !games ||
    !e.uncertain_measures.includes("games") ||
    !games.every(Number.isSafeInteger) ||
    typeof games[0] !== "number" ||
    typeof games[1] !== "number" ||
    games[0] < 1 ||
    games[1] <= games[0]
  )
    return false;
  const [lo, hi] = v.range;
  if (
    !Number.isSafeInteger(lo) ||
    !Number.isSafeInteger(hi) ||
    lo < 0 ||
    lo > games[0] ||
    hi > games[1]
  )
    return false;
  const other = c.outcome === "wins" ? "losses" : "wins";
  const w = x.values[other];
  if (!w) return true;
  if (!coherent(w)) return false;
  const [low, high] = w.range ?? [w.raw!, w.raw!];
  return (
    Number.isSafeInteger(low) &&
    Number.isSafeInteger(high) &&
    low >= 0 &&
    lo + low <= games[0] &&
    hi + high >= games[1] &&
    hi + low <= games[1] &&
    lo + high <= games[1]
  );
}

// A page can establish an individual placement or a range even if the
// complete order cannot be drawn. Never infer a winner from the first
// visible line. A certified place and its underlying value are independent.
export function firstClaim(a: Facts) {
  const {
    source: r,
    scope: q,
    rankingBy: rank,
    subject,
    measures: [primary],
    standings,
    coverage,
  } = a;
  const summary = openingSummary(a);
  const record =
    primary?.basis === "record" &&
    !("view" in r) &&
    r.request.calculation === "record" &&
    primary.key === "primary";
  const c = record
    ? {
        ...primary,
        basis: "fraction" as const,
        metric: "win_pct",
        outcome: "win_pct",
      }
    : primary;
  const winning = c?.outcome === "win_pct";
  // A missing appearance can add a win without changing any loss
  // (or vice versa). The games endpoint can certify its entire answer
  // while the study marks the supporting GP incomplete.
  const fixedResults =
    !!c &&
    finalCount(c) &&
    a.measures.length === 1 &&
    a.whole &&
    r.membership_complete &&
    r.rank_complete &&
    !!coverage.excluded &&
    !coverage.additional &&
    !coverage.possible?.length &&
    a.rows.every((x) => {
      const e = x.row.evidence;
      return (
        e?.eligibility_complete &&
        e.membership_complete &&
        !x.values[c.key]?.uncertain &&
        !x.values[c.key]?.range &&
        e.uncertain_measures.every((k) =>
          ["games", "first_date", "last_date"].includes(k),
        )
      );
    });
  const results = a.measures.slice(1).filter((m) => m.key !== "percentile");
  const withResults =
    winning &&
    results.length > 0 &&
    a.validRecords &&
    results.every(finalCount);
  if (
    !q ||
    !rank ||
    !c ||
    rank.key !== c.key ||
    rank.within.length ||
    !standings ||
    !a.generation ||
    !a.uniqueDrills ||
    (a.ids.length &&
      !(
        a.ids.length > 1 &&
        a.by.length === 1 &&
        a.whole &&
        coverage.rank === true &&
        coverage.membership === true &&
        a.ids.length === a.rows.length &&
        a.ids.every((id) => a.rows.some((s) => s.id === id))
      )) ||
    a.period ||
    a.purpose !== "ranking" ||
    (!a.validRecords && !winning) ||
    !a.by.includes(subject) ||
    a.by.length > 2 ||
    (!summary && !firstPage(a, standings.size)) ||
    r.drill != null ||
    (r.complete !== false &&
      !(fixedResults && r.complete && !("view" in r) && r.display_complete)) ||
    q.game_ids?.length ||
    (q.basis && q.basis !== "game") ||
    a.having.some(
      (t) =>
        t.column !== "games" ||
        !["ge", "gt"].includes(t.op) ||
        typeof t.value !== "number" ||
        !Number.isFinite(t.value),
    ) ||
    c.extreme ||
    (c.outcome &&
      !finalCount(c) &&
      (!winning || (results.length && !withResults))) ||
    c.perMinutes ||
    (c.derived && !c.quotient) ||
    (!c.quotient &&
      !["total", "average", "fraction", "count"].includes(c.basis))
  )
    return;
  if ("calculation" in q) {
    if (
      q.court_minutes ||
      q.split_by_player ||
      q.matchup ||
      q.sequence ||
      "view" in r ||
      r.context_only
    )
      return;
  } else if (
    !("view" in r) ||
    r.support ||
    r.withheld?.length ||
    r.request.stages.length !== 1 ||
    r.stages.length !== 1 ||
    r.stages[0].name !== r.view ||
    r.stages[0].groups !== r.group_count ||
    (summary &&
      (r.stages[0].complete !== false ||
        r.stages[0].rank_complete !== r.rank_complete ||
        r.stages[0].membership_complete !== r.membership_complete)) ||
    (r.stages[0].additional_possible_groups ?? 0) !==
      (coverage.additional ?? 0) ||
    r.stages[0].excluded?.withheld_subjects ||
    q.member ||
    q.boundary ||
    q.opposed ||
    q.window ||
    q.shots ||
    q.subtotals?.length ||
    q.grid ||
    q.bands?.length ||
    !q.rank ||
    q.rank.focus_id ||
    q.rank.weight
  )
    return;
  const key = a.by.find((k) => k !== subject);
  if (a.by.length === 2 && !key) return;
  const labels = new Map<Sample, string>(),
    seen = new Set<string>();
  const rows =
    summary ??
    [...standings.values()].sort((x, y) => x.position! - y.position!);
  const [first] = rows;
  if (!first || first.position !== 1) return;
  // A secure position and a known list of co-leaders are separate
  // claims. The first source row may be the one that can still fall.
  const openTie =
    first.tied > 1 &&
    !r.rank_complete &&
    rows.some(
      (p) => p.position === 1 && p.x.row.evidence?.ties_complete === false,
    );
  const leading = rows.filter((p) => p.position === 1);
  const settledTie =
    first.tied > 1 && leading.every((p) => confirmedFirst(p.x.row.evidence));
  if (first.tied !== 1 && !openTie && !settledTie) return;
  const fixed = leading.filter((p) => p.certain);
  const front = fixed.length ? fixed : leading;
  const x = front[0].x,
    ev = x.row.evidence!;
  if (!ev) return;
  const secure = confirmedFirst(ev);
  const shared =
    ev.membership_complete &&
    ev.eligibility_complete &&
    ev.position_complete === true &&
    ev.ties_complete === false;
  const supportedOnly =
    "view" in r &&
    !r.rank_complete &&
    r.notes.some((n) => tagged(r, n, "unknown_inputs"));
  // A place in the verified subset is available even if the engine
  // cannot bound the metric. Never turn it into a final place or score.
  const noBounds = (s: Sample) => {
    const e = s.row.evidence,
      w = s.values[c.key];
    return (
      supportedOnly &&
      e?.uncertain_measures.includes(c.key) &&
      e.position_complete === false &&
      !e.value_ranges[c.key] &&
      w.raw == null
    );
  };
  const openScore =
    noBounds(x) &&
    ev.eligibility_complete === false &&
    ev.ties_complete === false &&
    ev.membership_complete === false &&
    r.notes.some((n) => tagged(r, n, "provisional_rank"));
  const verified =
    !("view" in r) && r.notes.some((n) => tagged(r, n, "verified_values"));
  if (
    (r.rank_complete && !secure) ||
    (!openTie &&
      !openScore &&
      !settledTie &&
      !shared &&
      !r.rank_complete &&
      !key &&
      !rows.some((p) => p.x.values[c.key].range) &&
      !ev.rank_range) ||
    (!secure && !shared && !key && !ev.rank_range && !openTie && !openScore)
  )
    return;
  // An unverified place must be tied to a real excluded population.
  if (!secure && !coverage.excluded && !coverage.additional) return;
  if (
    coverage.additional &&
    (!Number.isSafeInteger(coverage.additional) ||
      coverage.additional < (coverage.possible?.length ?? 0))
  )
    return;
  for (const { x: s, position, tied } of rows) {
    const y = s.row,
      e = y.evidence,
      w = s.values[c.key];
    const id = JSON.stringify([s.id, key && s.groups[key]]);
    const range = e?.rank_range;
    const unresolved = noBounds(s) && (s !== x || openScore);
    if (
      !e ||
      (record && !scoreProof(s)) ||
      !s.id ||
      !s.name ||
      !meetsMinimums(a, s) ||
      seen.has(id) ||
      s.groups[subject] !== s.id ||
      Object.keys(s.groups).length !== a.by.length ||
      (openTie &&
        position === 1 &&
        (e.ties_complete !== false ||
          (e.position_complete && !e.membership_complete))) ||
      !position ||
      !tied ||
      !placementAgrees(y, position, tied) ||
      (finalCount(c) &&
        !countMatches(s, c) &&
        !possibleCount(s, c) &&
        !(
          fixedResults &&
          "keys" in y &&
          s.games == null &&
          e.uncertain_measures.includes("games") &&
          countMatches({ ...s, games: exposure(a, s, record)?.lower }, c)
        )) ||
      [tied, position].some((z) => !Number.isSafeInteger(z) || z < 1) ||
      position + tied - 1 > r.group_count ||
      (rank.cutoff && position > rank.cutoff) ||
      (e.position_complete && !e.eligibility_complete) ||
      (r.rank_complete && (!e.position_complete || !e.ties_complete)) ||
      (range &&
        (range.length !== 2 ||
          !range.every(Number.isSafeInteger) ||
          range[0] < 1 ||
          range[0] > position ||
          range[1] < position ||
          (e.position_complete &&
            (range[0] !== position || range[1] !== position)))) ||
      ("outcomes" in e && e.outcomes?.length) ||
      ("keys" in y && (!y.labels[subject] || y.context.empty)) ||
      (w.range &&
        (w.range[0] >= w.range[1] ||
          (w.raw != null && (w.raw < w.range[0] || w.raw > w.range[1])))) ||
      (w.uncertain &&
        !w.range &&
        !verified &&
        !unresolved &&
        !variableVolume(s, c, record)) ||
      (winning &&
        !unresolved &&
        !variableVolume(s, c, record) &&
        (w.range
          ? !plausibleShots(w, e.rate_ranges?.win_pct)
          : !verifiedShots(w.inputs, w.raw) ||
            w.inputs[1] !== s.games ||
            w.uncertain)) ||
      w.missing ||
      (!unresolved && !w.range && !Number.isFinite(w.raw))
    )
      return;
    seen.add(id);

    if (key) {
      const label = sampleCategory(a, s, key);
      if (!label) return;
      labels.set(s, label);
    }
  }
  if (!competition(rows, rank, !!summary || r.has_more || !rank.includeTies))
    return;
  const entry = key ? groupCredits(a, key, labels) : undefined;
  function credit(s: Sample) {
    const e = s.row.evidence!,
      v = s.values[c.key];
    const unsettled = openScore && noBounds(s);
    const exposureInfo =
      unsettled &&
      s.games == null &&
      e.uncertain_measures.includes("games") &&
      !e.value_ranges.games
        ? { games: undefined, lower: undefined }
        : exposure(a, s, record);
    const volume = variableVolume(s, c, record);
    if (
      !exposureInfo ||
      (!unsettled &&
        (!coherent(v) ||
          (exposureInfo.lower == null &&
            (!shot[c.metric] ||
              (!volume && !verifiedShots(v.inputs, v.raw)))) ||
          (v.uncertain &&
            !v.range &&
            !volume &&
            (!verified || confirmedFirst(e))) ||
          (!confirmedFirst(e) &&
            !e.eligibility_complete &&
            (!verified || !key)) ||
          (e.position_complete &&
            !e.ties_complete &&
            !(
              e.membership_complete &&
              e.eligibility_complete &&
              e.ties_complete === false
            )) ||
          (shot[c.metric] &&
            !v.range &&
            !volume &&
            (e.rate_ranges?.[c.key === "primary" ? c.metric : c.key]?.some(
              Boolean,
            ) ||
              !verifiedShots(v.inputs, v.raw))) ||
          (c.quotient && (!v.inputs || v.uncertain))))
    )
      return;
    return {
      x: s,
      v,
      ev: e,
      unsettled,
      score:
        record && "sample" in s.row
          ? s.row.sample.wins +
            "–" +
            s.row.sample.losses +
            (!s.certain ? " verified" : "")
          : withResults
            ? s.record?.value
            : undefined,
      ...exposureInfo,
      volume,
      category: entry?.get(s).when,
      supporting: a.measures.slice(1).filter((m) => {
        const w = s.values[m.key];
        return (
          !(withResults && s.record && finalCount(m)) &&
          !m.derived &&
          m.metric !== "games" &&
          coherent(w) &&
          (!w.uncertain || !!w.range) &&
          (m.outcome !== "win_pct" ||
            plausibleShots(w, e.rate_ranges?.win_pct)) &&
          (!shot[m.metric] || w.range || verifiedShots(w.inputs, w.raw))
        );
      }),
    };
  }
  const credits = front.map((p) => credit(p.x));
  if (!credits.every((v) => v != null)) return;
  // Keep the verified order separate from the eventual positions. A
  // missing value on another row can never erase a known placement.
  const partial = {
    confirmed: secure,
    mark(row: Sample["row"]) {
      const p = standings.get(row);
      if (!p || p.certain) return;
      const bounds = row.evidence?.rank_range;
      return (
        (p.tied > 1 ? "T" : "#") +
        p.position +
        " verified\n" +
        (bounds ? "Possible " + bounds.join("–") : "Provisional")
      );
    },
    reading(row: Sample["row"], k: string) {
      const w = standings.get(row)?.x.values[k];
      const m = a.measures.find((m) => m.key === k);
      if (record && k === "primary") return;
      if (!m || !w?.uncertain || !coherent(w)) return;
      if (w.range) return "Possible " + rankedRange(m, w.range);
      if (k === c.key && verified && w.raw != null) return "Verified " + w.text;
    },
  };
  return {
    ...credits[0],
    fixedResults,
    c,
    secure,
    shared,
    partial,
    entry,
    credits,
    record,
    settledTie,
    openScore,
    verifiedTie: openTie || settledTie ? first.tied : undefined,
  };
}
