import { percentileReadings } from "./peerField";
import { possibleAdditions } from "./answerNotes";
import { tagged } from "../../api/notes";
import { undefinedRate, missingRest } from "./answerNotes";
import { attemptField } from "../../lib/statLines";
import { plural } from "../../lib/resultDisplay";
import { noAttemptsLabel } from "../../lib/shooting";
import type { Facts, EvidenceFacts, Sample } from "./answer";
import { scopeParts } from "./answerScope";

// In a games table, a qualified player with 0 attempts can remain on
// the page without a rank. Study stages instead count excluded values.
// Neither is a zero percentage, missing evidence or a failed minimum.
export function zeroAttempts(a: Facts, x: Sample) {
  const [metric] = a.measures;
  const value = x.values[metric.key];
  const { row } = x;
  return (
    metric.basis === "fraction" &&
    !!x.games &&
    x.certain &&
    value.noAttempts &&
    row.rank == null &&
    row.evidence?.verified_rank == null &&
    row.evidence?.verified_tied == null &&
    row.evidence?.position_complete !== false &&
    row.evidence?.ties_complete !== false
  );
}

// A group may survive every filter yet lack a defined ranking value.
// Balance the stage accounts before stating the denominator.
export function rankedFieldSize(a: Facts) {
  const { source: r, rankingBy: rank } = a;
  if (
    !("view" in r) ||
    !rank ||
    !a.complete ||
    a.coverage.excluded ||
    !r.complete ||
    r.drill != null ||
    r.offset
  )
    return;
  const m = r.stages.find((x) => x.name === r.view);
  if (
    !m?.complete ||
    !m.membership_complete ||
    !m.rank_complete ||
    m.groups !== r.group_count ||
    m.excluded.unresolved ||
    m.excluded.withheld_subjects
  )
    return;
  const dropped = m.excluded.calculated_filters ?? 0,
    below = m.excluded.below_cutoff ?? 0,
    missing = m.excluded.undefined_rank ?? 0;
  const size = m.groups + below;
  if (
    ![size, m.inputs, m.groups, below, missing, dropped].every(
      (n) => Number.isSafeInteger(n) && n >= 0,
    ) ||
    (!rank.cutoff && below) ||
    m.inputs !== size + missing + dropped
  )
    return;
  return { size, missing, dropped, below: m.excluded.below_cutoff };
}

// The denominator describes the ranked field before focus/cutoff,
// independently of the number of records in this particular page.
export function percentileField(a: Facts) {
  const { source: r, rankingBy: rank } = a;
  if (
    !("view" in r) ||
    !rank ||
    !a.complete ||
    !r.complete ||
    r.drill != null ||
    r.offset ||
    a.by.length !== 1 ||
    a.by[0] !== a.subject ||
    rank.within.length ||
    !a.rows.length
  )
    return;
  const first = a.rows[0].row;
  const size =
    a.coverage.excluded && "keys" in first
      ? first.evidence.peer_count
      : rankedFieldSize(a)?.size;
  if (!size) return;
  const details = percentileReadings(a, a.rows, size);
  if (details) return { ...details, size };
}

// The field before a requested cutoff is not necessarily the number
// displayed (or even the number with a defined rank). Qualifiers include
// anyone excluded solely for a zero denominator.
export function qualifiedBeforeLimit(
  a: Facts,
  entry?:
    | "opponent"
    | "matchup"
    | "pair"
    | "pair split"
    | "pair performance"
    | "stretch"
    | "end date"
    | "split"
    | "month"
    | "season"
    | "team game"
    | "performance"
    | `${"team" | "player"} ${"season" | "month"}`,
) {
  const r = a.source;
  if (
    !a.rankingBy?.cutoff ||
    !a.complete ||
    a.coverage.excluded ||
    !r.complete ||
    r.drill != null ||
    r.offset ||
    (!entry && a.ids.length) ||
    (!entry && (a.by.length !== 1 || a.by[0] !== a.subject))
  )
    return;
  let size: number | undefined;
  if ("view" in r) {
    const sizes = rankedFieldSize(a);
    if (!sizes || sizes.below == null || sizes.dropped) return;
    size = sizes.size + sizes.missing;
  } else size = r.qualified_group_count;
  if (size != null && Number.isSafeInteger(size) && size > r.group_count)
    return plural(size, entry ?? a.subject) + " qualified";
}

// An uncertain top cutoff is separate from a missing individual value.
// The same field can have a verified order, or no reportable positions.
export function openStandings(a: Facts, ordered: boolean | "splits" = false) {
  const { source: r, scope: q, rankingBy: rank, coverage } = a;
  if (
    !rank ||
    (!ordered && (!rank.cutoff || !rank.includeTies || !a.whole)) ||
    rank.within.length ||
    !q ||
    (ordered !== "splits" && (a.by.length !== 1 || a.by[0] !== a.subject)) ||
    a.ids.length ||
    a.period ||
    !a.generation ||
    r.complete !== false ||
    a.confirmed ||
    (q.basis && q.basis !== "game") ||
    q.game_ids?.length ||
    (!ordered && a.measures.length !== 1) ||
    (rank.measure.derived && !(ordered && rank.measure.perMinutes)) ||
    (!(ordered && rank.measure.extreme) &&
      ![
        "average",
        "total",
        "count",
        ...(ordered ? ["percent", "fraction"] : []),
      ].includes(rank.measure.basis))
  )
    return;
  if ("view" in r) {
    const m = r.stages[0];
    if (
      !("kind" in q) ||
      q.opposed ||
      q.member ||
      q.boundary ||
      q.subtotals?.length ||
      q.bands?.length ||
      q.grid ||
      (q.compute?.length && !rank.measure.perMinutes) ||
      q.window ||
      q.shots ||
      q.rank?.focus_id ||
      q.rank?.percentile ||
      q.rank?.weight ||
      r.support ||
      r.withheld?.length ||
      r.stages.length !== 1 ||
      r.request.stages.length !== 1 ||
      m.name !== r.view ||
      m.name !== q.name ||
      m.groups !== r.group_count ||
      m.complete !== false ||
      m.membership_complete !== r.membership_complete ||
      r.rank_complete !== false ||
      m.rank_complete !== false ||
      m.excluded.withheld_subjects ||
      m.additional_possible_groups !== coverage.additional
    )
      return;
  } else if (
    r.context_only ||
    r.rank_complete === true ||
    // The engine certified this page. Each shown row must still prove its
    // own place, and who else may qualify below it stays in the note.
    (r.display_complete === true && !ordered)
  )
    return;
  const n = coverage.additional,
    names = coverage.possible ?? [];
  if (n != null && (!Number.isSafeInteger(n) || n < names.length)) return;
  const others = n ? possibleAdditions(a, !r.group_count) : undefined;
  const reason = missingRest([], [rank.measure.metric]);
  return { others, rank, reason };
}

function noPositions(a: Facts) {
  const field = openStandings(a);
  if (
    !field?.others ||
    a.coverage.membership !== false ||
    a.coverage.rank !== false ||
    !("view" in a.source) ||
    a.purpose !== "empty"
  )
    return;
  const { rank, others, reason } = field;
  return {
    who: undefined,
    finding: rank.title + " by " + a.subject,
    title: "No confirmed positions",
    scope: [...scopeParts(a), rank.limit].join(" · "),
    notices: [
      others + ".",
      ...(reason ? [reason] : []),
      ...a.notices.filter((n) => !tagged(a.source, n, "no_positions")),
    ],
  };
}

export function rankPopulation(a: Facts) {
  const {
    source: r,
    scope: q,
    measures: [c],
    subject,
    by,
    ids,
    rows,
  } = a;
  if (!rows.length && !r.complete) {
    const empty = noPositions(a);
    if (empty) return { unranked: new Set<Sample>(), empty };
    return;
  }
  if (
    !a.rank ||
    !q ||
    !c ||
    !a.complete ||
    !r.complete ||
    a.coverage.excluded ||
    r.offset ||
    r.drill != null ||
    by[0] !== subject ||
    by.length > 2 ||
    (q.basis && q.basis !== "game") ||
    ("calculation" in q
      ? q.sequence ||
        q.matchup ||
        q.analysis?.within.length ||
        (q.analysis?.rank_by && q.analysis.rank_by !== c.key)
      : q.member ||
        q.shots ||
        q.boundary ||
        q.window ||
        q.bands?.length ||
        q.grid ||
        q.opposed ||
        q.subtotals?.length ||
        q.rank?.column !== c.key ||
        q.rank?.within?.length ||
        q.rank?.focus_id ||
        q.rank?.weight ||
        q.rank?.percentile)
  )
    return;
  const unranked = new Set<Sample>();
  let absent = 0;
  let top: number | null | undefined;
  if ("view" in r) {
    const meta = r.stages.find((s) => s.name === r.view);
    if (
      !("kind" in q) ||
      r.request.stages.length !== 1 ||
      r.support ||
      !meta?.complete ||
      !meta.membership_complete ||
      !meta.rank_complete ||
      !r.rank_complete ||
      !r.membership_complete ||
      meta.excluded.withheld_subjects
    )
      return;
    absent = meta.excluded.undefined_rank ?? 0;
    top = q.rank?.top;
  } else {
    top = r.request.analysis?.top ?? r.request.limit;
    if (!r.group_count && (r.request.analysis?.top || r.request.include_ties)) {
      absent = r.qualified_group_count ?? 0;
    } else {
      for (const x of rows) if (zeroAttempts(a, x)) unranked.add(x);
      absent = unranked.size;
    }
  }
  if (!Number.isSafeInteger(absent) || absent < 1) return;
  const ranked = r.group_count - unranked.size;
  const unit =
    by[1] === "game"
      ? "performance"
      : by[1] && ids.length === 1
        ? by[1]
        : by.length > 1
          ? "group"
          : subject;
  const attempt = attemptField(c.metric);
  const noShots =
    !!attempt &&
    a.steps.some(
      (s) =>
        "stat" in s &&
        (!s.owner || s.owner === "subject") &&
        s.stat === attempt &&
        s.max_value === 0 &&
        !s.strict_max,
    );
  // The engine also supplies a general formula note. It stays in What
  // counted. Once this exact exclusion is explained, don't repeat it.
  const explained = (unranked.size > 0 || noShots) && undefinedRate(r, c);
  const reason = "no defined " + c.label;
  const known = "view" in r || a.whole;
  const scope = scopeParts(a);
  const note = [
    !top && known && plural(ranked, unit) + " ranked",
    absent + " unranked" + (known ? "" : " on this page") + " (" + reason + ")",
  ]
    .filter(Boolean)
    .join(" · ");
  if (ranked > 0 && rows.some((x) => !unranked.has(x)))
    return { unranked, note, explained, ranked: known ? ranked : undefined };
  if (!a.whole && !unranked.size) return;
  const first = rows[0];
  const person = ids.length === 1 && (!first || first.id === ids[0]);
  const who = person
    ? first?.name ||
      a.identities?.[subject === "player" ? "players" : "teams"].find(
        (x) => x.id === ids[0],
      )?.name ||
      (subject === "player" ? "Player " : "Team ") +
        ids[0] +
        " · name unavailable"
    : undefined;
  const title =
    "No defined " + c.label + " to rank" + (a.whole ? "" : " on this page");
  const finding = [
    (a.rank === "desc" ? "Highest " : "Lowest ") + c.label,
    by[1] && "by " + by[1],
    top && "· Top " + top,
  ]
    .filter(Boolean)
    .join(" ");
  const conditions = [
    ...(a.whole ? [plural(absent, unit) + " qualified"] : []),
    unranked.size > 0 && !noShots && noAttemptsLabel(c.metric),
    ...scope,
  ]
    .filter(Boolean)
    .join(" · ");
  const notices = [...a.notices, a.shooting?.absence].filter(
    (s): s is string => !!s && s !== explained,
  );
  return {
    unranked,
    explained,
    ranked: known ? ranked : undefined,
    empty: { title, who, finding, scope: conditions, notices },
  };
}

export type RankPopulation = ReturnType<typeof rankPopulation>;

// Confirmed top rows and a complete population are different claims.
// The final rank needs explicit row and population proofs. The full
// field and the number who qualified still require completePopulation.
export function shownCutoff(a: EvidenceFacts) {
  const { source: r, coverage, rankingBy: rank } = a;
  const n = coverage.excluded;
  if (
    !n ||
    !Number.isSafeInteger(n) ||
    n < 1 ||
    !rank ||
    (!rank.cutoff &&
      (r.drill != null ||
        r.offset ||
        rank.within.length ||
        !(
          a.whole ||
          (r.has_more &&
            r.page_size === r.rows.length &&
            r.group_count > r.rows.length)
        ))) ||
    !a.generation ||
    a.purpose !== "ranking" ||
    !a.uniqueDrills ||
    r.complete == null ||
    !r.rank_complete ||
    !r.membership_complete ||
    coverage.possible?.length ||
    coverage.additional ||
    ("view" in r
      ? r.withheld?.length ||
        !r.stages.some(
          (s) =>
            s.name === r.view &&
            s.groups === r.group_count &&
            s.complete === r.complete &&
            s.rank_complete &&
            s.membership_complete,
        ) ||
        r.stages.some(
          (s) => s.additional_possible_groups || s.excluded.withheld_subjects,
        )
      : !r.display_complete || r.context_only) ||
    !a.rows.length ||
    a.rows.some((x) => {
      const e = x.row.evidence;
      return (
        !e ||
        !x.certain ||
        !e.position_complete ||
        !e.ties_complete ||
        !Number.isSafeInteger(e.verified_rank) ||
        !e.verified_rank ||
        e.verified_rank < 1 ||
        e.verified_rank !== x.row.rank ||
        !Number.isSafeInteger(e.verified_tied) ||
        !e.verified_tied ||
        e.verified_tied < 1 ||
        e.verified_tied !== x.row.tied ||
        e.verified_rank > (rank.cutoff ?? r.group_count) ||
        e.rank_range ||
        x.values[rank.key]?.raw == null ||
        x.values[rank.key].uncertain
      );
    })
  )
    return;
  const knownPeers =
    "view" in r &&
    r.complete &&
    a.rows.every((x) => "keys" in x.row && x.row.evidence.peer_count) &&
    !r.notes.some((n) => tagged(r, n, "wider_qualification"));
  return {
    excluded: n,
    warning:
      "Shown ranks confirmed for this data update. " +
      plural(n, "unresolved " + a.subject + "-game record") +
      (rank.cutoff && !knownPeers
        ? " excluded. Eligibility outside these ranks may change."
        : !r.complete
          ? " excluded. Other values may change."
          : " excluded. Samples use verified games only."),
  };
}

// Only a complete result may authorize inspection, in particular when
// every individual placement is known but other values are unsettled.
export function confirmedCutoff(a: EvidenceFacts) {
  const r = a.source;
  if (!r.complete) return;
  const proof = shownCutoff(a);
  if (!proof) return;
  // A complete aggregate must enumerate each game exactly once before
  // an inline log can be matched to its source. A drill is only one page.
  const listed =
    !!a.rankingBy?.cutoff &&
    !("view" in r) &&
    a.whole &&
    a.rows.every(
      (x) =>
        !!x.games &&
        x.ids?.length === x.games &&
        x.ids.every(Boolean) &&
        new Set(x.ids).size === x.games &&
        !!x.dates &&
        "sample" in x.row &&
        x.row.sample.games === x.games &&
        Number.isSafeInteger(x.drill) &&
        x.drill >= 0 &&
        x.drill < r.group_count,
    );
  return { ...proof, listed };
}
