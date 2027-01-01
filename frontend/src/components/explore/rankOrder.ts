import { described } from "./answerMeasures";
import { firstPage, meetsMinimums, pageLeaders } from "./rankIntent";
import { annotation, notice, tagged } from "../../api/notes";
import { finalCount, countMatches } from "./outcome";
import {
  conservativeRanks,
  missingPlayingTime,
  coveredOrderNote,
  possibleAdditions,
  exclusionSummary,
} from "./answerNotes";
import { plural } from "../../lib/resultDisplay";
import { confirmedFirst } from "./groupFinding";
import type { Facts, Sample } from "./answer";

import { performanceBoard, supportingCredits } from "./rankEvent";
import {
  openStandings,
  shownCutoff,
  percentileField,
  type RankPopulation,
} from "./rankPopulation";
import { partitionedOrder, rankedIntervals, rankedParts } from "./rankInterval";
import {
  selectedField,
  competition,
  placementAgrees,
  type Position,
} from "./rankIntent";

// A sorted page, an individual position and a ranking within each group
// are not evidence for the global lead. Missing peers can affect ties.
function rankedRows(a: Facts, pool: RankPopulation) {
  const {
    scope: q,
    source: r,
    subject,
    by,
    measures: [c],
  } = a;
  const summary =
    a.purpose === "ranking" &&
    by.length === 1 &&
    by[0] === subject &&
    !a.rankingBy?.within.length &&
    !a.ids.length &&
    !c?.outcome &&
    !c?.derived &&
    !c?.extreme &&
    !c?.quotient
      ? pageLeaders(a)
      : undefined;
  if (
    !a.rank ||
    !a.standings ||
    !q ||
    !c ||
    (a.purpose !== "ranking" && a.purpose !== "linked") ||
    (r.offset && !summary) ||
    !a.uniqueDrills ||
    !a.validRecords ||
    !a.rankingBy ||
    (q.game_ids?.length && !by.includes("game")) ||
    (q.basis && q.basis !== "game") ||
    a.period === "quarters" ||
    a.period === "halves" ||
    (!c.extreme &&
      !c.quotient &&
      ![
        "record",
        "total",
        "fraction",
        "percent",
        "average",
        "count",
        "median",
        "deviation",
      ].includes(c.basis)) ||
    a.rankingBy.key !== c.key
  )
    return;
  const interval = rankedIntervals(a),
    bounded = interval?.bounded;
  const event = by.includes("game") ? performanceBoard(a) : undefined;
  const parts = !event && !interval ? rankedParts(a) : undefined;
  if (
    !event &&
    !interval &&
    !parts &&
    (a.purpose !== "ranking" || by.length !== 1 || by[0] !== subject)
  )
    return;
  const positions = summary ?? [...a.standings.values()];
  const partial = verifiedOrder(a, positions, !!parts);
  // A complete opening page can prove the top rows while a lower
  // secondary value is disputed. It grants no drill or chart access.
  const opening =
    r.complete === false &&
    "view" in r &&
    !r.support &&
    !interval &&
    !event &&
    !summary &&
    !a.rankingBy.within.length &&
    !a.rankingBy.cutoff &&
    r.request.stages.length === 1 &&
    firstPage(a, positions.length) &&
    a.rows.every((x) => {
      const e = x.row.evidence;
      return (
        e?.eligibility_complete &&
        e.membership_complete &&
        e.uncertain_measures?.length === 0 &&
        !Object.keys(e.value_ranges ?? {}).length &&
        !x.row.missing?.length &&
        a.measures.every((m) => !x.values[m.key].uncertain)
      );
    })
      ? shownCutoff(a)
      : undefined;
  const confirmed = interval?.confirmed ?? opening;
  if (
    !partial &&
    !bounded &&
    !confirmed &&
    (!r.complete || ((!a.complete || a.coverage.excluded) && !a.confirmed))
  )
    return;
  if (!event && a.rows.some((x) => !meetsMinimums(a, x))) return;
  if (!partial && event && a.rows.some((x) => !x.certain)) return;
  const { within } = a.rankingBy;
  if (
    within.length &&
    (!interval ||
      within.length !== 1 ||
      within[0] !== interval.partition ||
      !a.generation ||
      (!bounded && (!r.rank_complete || !r.membership_complete)) ||
      (!a.whole &&
        !(
          r.has_more &&
          r.rows.length === r.page_size &&
          r.group_count > r.rows.length
        )) ||
      partial ||
      pool?.unranked.size)
  )
    return;
  if (
    !a.groupedFloors &&
    a.floors.some(
      (f) =>
        !f.by.includes(subject) ||
        (f.by.length !== 1 &&
          !(interval && f.by.length === 2 && f.by.includes(interval.key))),
    )
  )
    return;
  const game = !!event;
  // A named personal best can have its own verified tie log and navigation.
  if (game && a.gameSamples?.mark) return;
  // A ranking restricted to named subjects must carry *that* field.
  // Never turn an incomplete selection into a league-wide finding.
  let selected;
  if (a.ids.length) {
    if (
      (!game && !interval && !parts && !a.whole) ||
      a.ids.length > 5 ||
      new Set(a.ids).size !== a.ids.length ||
      (game || interval || parts
        ? a.rows.some((x) => !x.id || !a.ids.includes(x.id))
        : a.ids.length < 2 || a.rows.length !== a.ids.length)
    )
      return;
    selected = selectedField(a);
    if (!selected) return;
  }
  const { cutoff: top, includeTies: included, limit, title } = a.rankingBy;
  const percentile =
    "kind" in q && q.rank?.percentile ? percentileField(a) : undefined;
  if ("calculation" in q) {
    if (
      (q.analysis?.rank_by && q.analysis.rank_by !== c.key) ||
      q.sequence ||
      q.split_by_player ||
      q.matchup ||
      q.court_minutes ||
      (!c.extreme &&
        ![
          "record",
          "average",
          "rate",
          "total",
          "count",
          "wins",
          "losses",
        ].includes(q.calculation))
    )
      return;
  } else {
    if (
      !("view" in r) ||
      (r.drill == null && r.support) ||
      r.request.stages.length !== 1 ||
      q.shots ||
      (q.window && !parts) ||
      (q.compute?.length &&
        !c.perMinutes &&
        !c.combination &&
        !(
          c.quotient &&
          a.measures.every((m) => m.key === "percentile" || described(m)) &&
          a.rows.every((x) =>
            a.measures.every((m) => !x.values[m.key].uncertain),
          ) &&
          a.rows.every(
            (x) => !x.values[c.key].uncertain && x.values[c.key].inputs,
          )
        )) ||
      q.rank?.focus_id ||
      (q.rank?.weight && !percentile) ||
      (q.rank?.percentile && !percentile) ||
      q.rank?.column !== c.key ||
      (!partial &&
        !bounded &&
        !confirmed &&
        (!r.rank_complete ||
          !r.membership_complete ||
          r.stages.some(
            (s) => !s.complete || !s.membership_complete || !s.rank_complete,
          )))
    )
      return;
  }
  const unique = new Set<string>();
  for (const { x, position, tied, certain, tiesCertain } of positions) {
    const key = JSON.stringify([
      x.id,
      parts
        ? parts.get(x).when
        : interval
          ? x.groups[interval.key]
          : game && x.groups.game,
    ]);
    if (
      (!partial &&
        !bounded &&
        !pool?.unranked.has(x) &&
        (!position ||
          !tied ||
          !certain ||
          !tiesCertain ||
          position !== x.row.rank ||
          tied !== x.row.tied ||
          !Number.isSafeInteger(position) ||
          !Number.isSafeInteger(tied) ||
          position < 1 ||
          tied < 1)) ||
      (finalCount(c) && !countMatches(x, c)) ||
      unique.has(key) ||
      !x.id ||
      !x.name ||
      (x.groups[subject] != null && x.groups[subject] !== x.id) ||
      ("keys" in x.row && !x.row.labels[subject])
    )
      return;
    unique.add(key);
  }
  // Keep tie membership and row order from the ranking, never a user sort.
  const active = positions
    .filter(({ x }) => !pool?.unranked.has(x))
    .sort((a, b) => a.position! - b.position!);
  if (
    !partial &&
    !interval &&
    (parts ||
      c.extreme ||
      c.quotient ||
      a.rankingBy.winning ||
      finalCount(c) ||
      (!!(a.confirmed || opening) && !a.rankingBy.cutoff)) &&
    (!competition(active, a.rankingBy, !!summary || r.has_more || !included) ||
      active.some(
        ({ x }) =>
          x.values[c.key].uncertain || !Number.isFinite(x.values[c.key].raw),
      ))
  )
    return;
  const sorted = partial?.sorted ?? active.map(({ x }) => x);
  return {
    sorted,
    confirmed,
    summary,
    active,
    percentile,
    partial,
    game,
    event,
    parts,
    interval,
    top,
    limit,
    selected,
    title,
    included,
  };
}

// A single selected row preserves the verified rank of its parent.
// It is neither the winner nor evidence of the size of the field.
export function selectedPerformance(a: Facts) {
  const r = a.source;
  if (
    r.drill == null ||
    !Number.isSafeInteger(r.drill) ||
    r.drill < 0 ||
    r.drill >= r.group_count ||
    r.has_more ||
    a.rows.length !== 1 ||
    a.rows[0].drill !== r.drill
  )
    return;
  if ("view" in r) {
    const s = r.support;
    if (
      !s ||
      s.count !== 1 ||
      s.records.length !== 1 ||
      s.linked_groups ||
      s.links.length ||
      s.scope
    )
      return;
  }
  const proof = rankedRows(a, undefined);
  if (!proof?.event) return;
  const [x] = proof.sorted;
  if (
    !x ||
    x.row.rank! > r.group_count ||
    x.values[a.measures[0].key].uncertain
  )
    return;
  return {
    heading:
      proof.partial?.heading ??
      (x.row.tied! > 1 ? "Tied for #" : "Rank #") + x.row.rank,
    warning: proof.partial?.warning,
    captionNotes: proof.partial?.captionNotes,
    detail: [proof.selected, proof.event.heading, proof.limit]
      .filter(Boolean)
      .join(" · "),
    credits: a.measures.slice(1).every((m) => m.basis === "total")
      ? supportingCredits(a, x)
      : undefined,
  };
}

export function places(a: Facts, pool: RankPopulation) {
  const {
    source: r,
    measures: [c],
  } = a;
  if (r.drill != null) return;
  const verified = rankedRows(a, pool);
  if (!verified) return;
  if (verified.partial)
    return {
      ...verified,
      tied: verified.partial.tied,
      leaders: verified.partial.leaders,
    };
  const { sorted, included, interval } = verified;
  if (interval && a.rankingBy?.within.length) {
    const result = partitionedOrder(a, interval, verified.active);
    if (!result) return;
    const { ordered, firsts, preview } = result;
    return {
      ...verified,
      sorted: ordered,
      partition: { entry: interval, firsts, preview },
      tied: undefined,
      leaders: firsts.flat(),
    };
  }
  const [x] = sorted;
  if (!x || x.row.rank !== 1) return;
  const tied = x.row.tied!;
  const leaders = sorted.filter((s) => s.row.rank === 1);
  if (
    leaders.length > tied ||
    (!verified.summary && !r.has_more && included && tied !== leaders.length) ||
    leaders.some(
      (l) =>
        l.row.tied !== tied ||
        !l.games ||
        !Number.isSafeInteger(l.games) ||
        !l.certain ||
        l.values[c.key].uncertain ||
        l.values[c.key].raw !== x.values[c.key].raw,
    )
  )
    return;
  return { ...verified, tied, leaders };
}

// A top list can be complete *on the verified inputs* while other games
// could still enter it. Only accept a full, consistent competition order
// of identified performances or aggregate samples. Never certify the population,
// infer the winner by sorting, or grant log or collection privileges.
function verifiedOrder(a: Facts, rows: Position[], split: boolean) {
  const { source: r, rankingBy: rank, coverage } = a;
  // A selected game carries its own placement, never the list's lead.
  const selected = r.drill != null;
  const game = a.by.includes("game");
  const field = !game && openStandings(a, split ? "splits" : true);
  // A page can establish who is first on the verified inputs, never the
  // size or certainty of the full population. Check its actual boundary:
  // a limit without ties can truncate the response before the next page.
  const leadingPage = firstPage(a, rows.length);

  if (
    r.complete !== false ||
    r.rank_complete === true ||
    (selected ? a.rows.length !== 1 || r.has_more || r.offset : !leadingPage) ||
    !a.generation ||
    !rank ||
    rank.within.length ||
    (game ? !rank.measure.extreme && rank.measure.basis !== "total" : !field) ||
    !a.rows.length ||
    (!coverage.excluded && !coverage.additional) ||
    [coverage.excluded, coverage.additional].some(
      (n) => n != null && (!Number.isSafeInteger(n) || n < 0),
    ) ||
    ("view" in r
      ? r.withheld?.length ||
        r.stages.length !== 1 ||
        r.stages[0].name !== r.view ||
        r.stages[0].complete ||
        r.stages[0].groups !== r.group_count ||
        r.stages[0].excluded.withheld_subjects
      : r.context_only)
  )
    return;
  const legacy =
    !("view" in r) &&
    r.rank_complete == null &&
    !r.additional_possible_groups &&
    rows.every((p) => !p.x.row.evidence);
  if (
    rows.some(({ x, position, tied }) => {
      const { row } = x,
        e = row.evidence;
      if (
        !position ||
        !tied ||
        !Number.isSafeInteger(position) ||
        !Number.isSafeInteger(tied) ||
        position < 1 ||
        (rank.cutoff != null && position > rank.cutoff) ||
        position + tied - 1 > r.group_count ||
        tied < 1 ||
        (row.rank != null && row.rank !== position) ||
        (row.tied != null && row.tied !== tied) ||
        (game
          ? "sample" in row &&
            row.sample.performances !== 1 &&
            !x.performance?.calculation
          : !x.games ||
            !Number.isSafeInteger(x.games) ||
            x.games < 1 ||
            !x.dates ||
            (rank.measure.metric === "games" &&
              x.games !== x.values[rank.key].raw) ||
            ("sample" in row &&
              (row.sample.performances !== x.games ||
                row.sample.games !== x.games ||
                row.game_ids.length !== Math.min(100, x.games) ||
                new Set(row.game_ids).size !== row.game_ids.length))) ||
        a.measures.some((c) => {
          const v = x.values[c.key];
          return !Number.isFinite(v.raw) || v.missing || v.uncertain || v.range;
        })
      )
        return true;
      if (!e) return !legacy || row.tied == null;
      const range = e.rank_range;
      return (
        !e.eligibility_complete ||
        !placementAgrees(row, position, tied) ||
        // A disputed zero-credit appearance changes GP but never an
        // independently verified total. Require explicit evidence for it.
        ("sample_complete" in e &&
          !e.sample_complete &&
          (game ||
            rank.measure.basis !== "total" ||
            !e.membership_complete ||
            e.position_complete !== true ||
            e.ties_complete !== true)) ||
        !Array.isArray(e.uncertain_measures) ||
        e.uncertain_measures.length ||
        !e.value_ranges ||
        Object.keys(e.value_ranges).length ||
        row.missing?.length ||
        ("outcomes" in e && e.outcomes?.length) ||
        (range &&
          (e.position_complete ||
            range.length !== 2 ||
            !range.every(Number.isSafeInteger) ||
            range[0] < 1 ||
            range[0] > position ||
            range[1] < position))
      );
    })
  )
    return;
  rows.sort((a, b) => a.position! - b.position!);
  const capped =
    !rank.includeTies &&
    rows.length === rank.cutoff &&
    r.group_count > rows.length;
  const more = r.has_more || capped;
  if (!selected && !competition(rows, rank, more)) return;
  const sorted = rows.map((p) => p.x);
  const first = rows[0],
    tied = first.tied;
  const leaders = selected ? [] : sorted.slice(0, tied);
  const conservative = conservativeRanks(a);
  const labels = new Map<Sample, string>();
  for (const p of rows) {
    if (p.certain) continue;
    const bounds = p.x.row.evidence?.rank_range;
    labels.set(
      p.x,
      [
        (p.tied > 1 ? "T" : "#") + p.position + " verified",
        bounds
          ? (conservative ? "Bounds " : "Possible ") + bounds.join("–")
          : "Provisional",
      ].join("\n"),
    );
  }
  const confirmed =
    !selected &&
    (leaders.length === tied ||
      (more && tied > rows.length && leaders.length === rows.length)) &&
    leaders.every((x) => confirmedFirst(x.row.evidence));
  const range =
    selected || leaders.length === 1
      ? first.x.row.evidence?.rank_range
      : undefined;
  const heading = selected
    ? [
        !first.certain && "Verified games",
        (tied > 1 && (first.tiesCertain || !first.certain)
          ? "Tied for #"
          : "Rank #") + first.position,
      ]
        .filter(Boolean)
        .join(" · ")
    : undefined;
  const tieUncertain = first.certain && !first.tiesCertain;
  const shared =
    !selected &&
    tied === 1 &&
    tieUncertain &&
    first.x.row.evidence?.membership_complete &&
    first.x.row.evidence.eligibility_complete;
  const secure = rows.filter(
    (p) => p.x.row.evidence?.membership_complete,
  ).length;
  const placesKnown = rows.every((p) => p.certain);
  const allStay = secure === rows.length;
  // Ranking proof above verifies the requested readings. Only extend that
  // assurance to shown figures such as GP with complete samples as well.
  const samplesKnown = rows.every(({ x }) => {
    const e = x.row.evidence;
    return e && "sample_complete" in e && e.sample_complete === true;
  });
  const calendar = field && field.reason;
  const excluded = exclusionSummary(a);
  const missingTime = missingPlayingTime(a);
  const additions = field ? field.others : possibleAdditions(a);
  const settled =
    !selected && allStay && placesKnown && rows.every((p) => p.tiesCertain);
  const describeField = (others = additions) => {
    // Nobody can enter ranks that are already secure.
    const additional = settled
      ? others?.replace(
          "could enter the ranking",
          "could qualify outside these ranks",
        )
      : others;
    return [
      excluded?.text ||
        (coverage.excluded &&
          plural(
            coverage.excluded,
            calendar
              ? a.subject === "team"
                ? "team game"
                : "appearance"
              : "unresolved " + a.subject + "-game record",
          ) + " excluded"),
      missingTime && coverage.excluded && additional
        ? "Separately, " + additional.replace(/^./, (c) => c.toLowerCase())
        : additional,
      secure > 0 &&
        secure < rows.length &&
        secure + " of " + rows.length + " guaranteed to stay on the list",
      selected
        ? first.certain && !tieUncertain
          ? "Other ranks or ties may change."
          : !first.certain && "Ranks or ties may change."
        : allStay && placesKnown
          ? rows.every((p) => p.tiesCertain)
            ? samplesKnown
              ? "Shown values, ranks and ties are secure."
              : "Shown ranks and ties are secure."
            : !shared && "Shown ranks are secure. Other ties may change."
          : confirmed
            ? "Other ranks or ties may change."
            : conservative && !missingTime && notice(r, "player_clock")
              ? "Unverified minutes may change ranks and ties."
              : calendar || "Ranks or ties may change.",
    ]
      .filter(Boolean)
      .join(" · ");
  };
  const fieldWarning = describeField();
  const rankLabel = !conservative
    ? "Provisional rank "
    : coverage.additional
      ? "Provisional rank bounds "
      : "Conservative rank bounds ";
  const placement =
    !selected && !shared && !confirmed && range
      ? rankLabel + range.join("–")
      : undefined;
  const warning = [
    selected && tieUncertain && "Tie uncertain",
    selected && !first.certain && !range && "Provisional rank",
    selected && range && rankLabel + range.join("–"),
    selected &&
      first.x.row.evidence?.membership_complete === false &&
      "May fall outside the list",
    shared && "First place secured · May share the lead",
    !selected &&
      !shared &&
      !confirmed &&
      (placement ?? "First place unconfirmed"),
    fieldWarning,
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    sorted,
    leaders,
    tied,
    confirmed,
    heading,
    placement,
    warning,
    fieldWarning,
    // Keep the two populations and the reason for the wide interval
    // on the card. The full field description retains named examples.
    cardFieldWarning:
      placement && missingTime
        ? describeField(possibleAdditions(a, false, true))
        : fieldWarning,
    captionNotes: a.notes?.filter(
      (n) =>
        coveredOrderNote(r, n, coverage.excluded, coverage.additional) ||
        excluded?.lines.includes(n) ||
        (coverage.additional && tagged(r, n, "changing_membership")) ||
        (calendar &&
          !confirmed &&
          coverage.excluded &&
          tagged(r, n, "excluded_context") &&
          annotation(r, n)?.count === coverage.excluded) ||
        tagged(r, n, "one_game"),
    ),
    mark: (row: Sample["row"]) => {
      const x = a.locate(row);
      return x && labels.get(x);
    },
  };
}
