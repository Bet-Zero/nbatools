import { percentileReadings, rankVolume } from "./peerField";
import { courtScope } from "./court";
import { playerName } from "../../lib/search";
import { rankedUnit } from "./rankIntent";
import { annotation, tagged } from "../../api/notes";
import { dateSpan } from "../../lib/displayDates";
import { amount, plural } from "../../lib/resultDisplay";
import { floorLabels } from "../../lib/statLines";
import type { Facts } from "./answer";
import { coveredOrderNote, displayNote } from "./answerNotes";
import { gameMinimum, scopeParts } from "./answerScope";
import { sampleParts, shootingPhrase } from "./gameScope";
import { nouns } from "./linePhrase";
import { focusPool } from "./studyContext";
import { sampleCount } from "./split";
import type { SingleFinding } from "./SingleAnswer";
import type { StudyStory } from "./studyStory";

function rankedField(m: import("../../api/notes").NoteSource) {
  const known = m.notes
    .map((n) => annotation(m, n))
    .filter((n) => n?.code === "individual_rank");
  return known.length === 1 ? known[0]?.count : undefined;
}
export function absentFocus(a: Facts) {
  const { source: r, scope: q, subject } = a;
  if (
    !q ||
    !("kind" in q) ||
    !("view" in r) ||
    !q.rank?.focus_id ||
    r.support ||
    !a.complete ||
    !a.whole ||
    a.rows.length ||
    !a.generation ||
    !r.complete ||
    !r.membership_complete ||
    !a.rankingBy ||
    r.request.stages.length !== 1 ||
    r.stages.length !== 1 ||
    a.by.join() !== subject ||
    r.withheld?.length ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    q.opposed ||
    q.member ||
    q.grid ||
    q.boundary
  )
    return;
  const m = r.stages[0],
    id = q.rank.focus_id;
  if (
    m.name !== r.view ||
    m.groups ||
    !m.complete ||
    !m.membership_complete ||
    m.excluded.withheld_subjects
  )
    return;
  const count = rankedField(m);
  if (
    count == null ||
    !Number.isSafeInteger(count) ||
    count < 0 ||
    count > m.inputs
  )
    return;
  const court = courtScope(a);
  const who =
    (subject === "player"
      ? playerName(a.identities, id)
      : a.identities?.teams.find((t) => t.id === id)?.name) ||
    "Selected " + subject;
  return {
    who,
    title: "Not ranked",
    finding:
      a.rankingBy.measure.label + " · " + plural(count, subject) + " ranked",
    scope: (court ? [...court.scope, ...court.details] : scopeParts(a)).join(
      " · ",
    ),
    notices: (court?.notes ?? a.notices).filter(
      (n) => !tagged(r, n, "individual_rank"),
    ),
  };
}

// Focus is applied after ordering the field. The page therefore proves
// neither a field of one nor the top spot. A verified position can be
// secure even if other positions are not.
export function focusRank(a: Facts) {
  const {
    source: r,
    scope: q,
    rankingBy: order,
    subject,
    rows: [x],
  } = a;
  if (
    !q ||
    !("kind" in q) ||
    !("view" in r) ||
    !q.rank?.focus_id ||
    !order ||
    a.rows.length !== 1 ||
    !a.generation ||
    (r.support
      ? !q.basis ||
        q.basis === "game" ||
        !a.complete ||
        r.drill !== 0 ||
        !a.uniqueDrills ||
        x.drill !== r.drill ||
        r.group_count !== 1
      : !a.whole) ||
    r.request.stages.length !== 1 ||
    r.view !== q.name ||
    r.stages.length !== 1 ||
    q.rank.within?.length ||
    (q.rank.weight && !q.rank.percentile) ||
    q.rank.top ||
    a.by.length !== 1 ||
    a.by[0] !== subject ||
    x.id !== q.rank.focus_id ||
    !("keys" in x.row) ||
    !x.row.labels[subject] ||
    !x.games ||
    x.games < 1 ||
    !Number.isSafeInteger(x.games) ||
    !x.certain ||
    r.withheld?.length ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    q.window ||
    q.opposed ||
    q.boundary ||
    q.member ||
    q.subtotals?.length ||
    q.grid ||
    q.bands?.length
  )
    return;
  const m = r.stages[0],
    row = x.row,
    { evidence: e } = row,
    c = order.measure;
  const val = x.values[c.key],
    pos = a.standings?.get(row);
  if (
    m.name !== r.view ||
    m.groups !== 1 ||
    !m.membership_complete ||
    !r.membership_complete ||
    m.excluded.withheld_subjects ||
    !pos?.position ||
    !Number.isSafeInteger(pos.position) ||
    pos.position < 1 ||
    !e.verified_tied ||
    !Number.isSafeInteger(e.verified_tied) ||
    e.verified_tied < 1 ||
    ((pos.certain || row.rank != null) && row.rank !== pos.position) ||
    ((pos.tiesCertain || row.tied != null) && row.tied !== pos.tied) ||
    (r.rank_complete &&
      (!pos.certain || !pos.tiesCertain || m.rank_complete === false)) ||
    val.uncertain ||
    val.range ||
    val.missing ||
    !Number.isFinite(val.raw) ||
    row.missing?.includes(c.key)
  )
    return;
  const bounds = e.rank_range;
  if (
    bounds &&
    (pos.certain ||
      bounds.length !== 2 ||
      !bounds.every(Number.isSafeInteger) ||
      bounds[0] < 1 ||
      bounds[0] > pos.position ||
      bounds[1] < pos.position)
  )
    return;
  const reported = rankedField(m);
  const count = e.peer_count ?? reported;
  if (reported != null && reported !== count) return;
  const percentile = q.rank.percentile
    ? percentileReadings(a, [x], count)
    : undefined;
  if (q.rank.percentile && !percentile) return;
  if (
    count != null &&
    (!Number.isSafeInteger(count) ||
      count < pos.position + pos.tied - 1 ||
      count > m.inputs)
  )
    return;
  const pool = count ? plural(count, subject) : focusPool(r, q);
  const partial = !r.complete || !r.rank_complete;
  const provisional = !pos.certain;
  const heading = [provisional && "Provisional", c.label + " rank"]
    .filter(Boolean)
    .join(" · ");
  const value = (pos.tied > 1 && pos.tiesCertain ? "T-" : "#") + pos.position;
  const unit = pool ? "of " + pool : "";
  const steps = q.steps ?? [];
  const conditioned = sampleParts(
    steps,
    { identities: a.identities },
    a.period,
    subject === "team",
  );
  const role =
    steps.length === 1 &&
    "field" in steps[0] &&
    steps[0].field === "role" &&
    steps[0].side !== "opponent"
      ? steps[0].value
      : undefined;
  const basis = role
    ? plural(x.games, role === "bench" ? "bench appearance" : "start")
    : conditioned
      ? [sampleCount(x.games, conditioned.noun), conditioned.suffix]
          .filter(Boolean)
          .join(" ")
      : plural(x.games, "game");
  const sample = val.text + " " + rankedUnit(c) + " · " + basis;
  const attempt =
    [a.shooting?.inputs(row).basis || rankVolume(c, x), percentile?.label(x)]
      .filter(Boolean)
      .join(" · ") || undefined;
  const court = courtScope(a);
  const scope = (
    court
      ? [...court.scope, ...court.details]
      : scopeParts(a, conditioned ? "briefRank" : "all")
  ).join(" · ");
  const excluded = m.excluded.unresolved;
  const warning = [
    provisional
      ? bounds
        ? "Provisional rank " + bounds.join("–")
        : "On verified games · Position may change"
      : partial
        ? r.rank_complete
          ? "Rank confirmed · Other values may change"
          : "Rank confirmed · Other positions may change"
        : "",
    !pos.tiesCertain
      ? "Tie uncertain"
      : pos.tied > 1 && plural(pos.tied, subject) + " tied for this rank",
    excluded && plural(excluded, "unresolved record") + " excluded",
  ]
    .filter(Boolean)
    .join(" · ");
  const conditions = [
    order.order === "asc" && "Lowest first",
    percentile?.context,
    c.basis === "average" && !gameMinimum(a) && "No minimum games set",
    a.shooting?.absence,
    x.games < 5 && "Small sample",
  ]
    .filter(Boolean)
    .join(" · ");
  const phrase = shootingPhrase(
    c.metric,
    val.text,
    c.basis === "total" ? "total" : c.basis === "average" ? "average" : "rate",
  );
  const shot = (
    {
      fg_pct: "from the field",
      fg3_pct: "from three",
      ft_pct: "from the line",
    } as Record<string, string>
  )[c.metric];
  const credit =
    !c.derived &&
    nouns[c.metric] &&
    (c.basis === "average" || c.basis === "total");
  const lead =
    x.name +
    (phrase?.verb ??
      (shot
        ? " shot "
        : credit
          ? c.basis === "average"
            ? " averaged "
            : " totaled "
          : " recorded "));
  const figure =
    phrase?.figure ??
    [val.text, shot || (credit ? nouns[c.metric] : c.label)].join(" ");
  const end =
    (q.basis === "clutch"
      ? " on clutch plays"
      : q.basis === "shots"
        ? " on qualifying shots"
        : "") +
    " in " +
    basis +
    ".";
  const dates = x.dates && dateSpan(...x.dates);
  const notices = (court?.notes ?? a.notices)
    .filter(
      (n) =>
        !coveredOrderNote(r, n, excluded) &&
        !(percentile && tagged(r, n, "percentile")) &&
        !tagged(
          r,
          n,
          "individual_rank",
          "marked_values",
          "one_game",
          "roles",
          "no_attempt_floor",
        ),
    )
    .map((n) => displayNote(n, r));
  const line: SingleFinding = {
    x,
    heading,
    readings: [{ value, unit }],
    basis: [sample, attempt].filter(Boolean).join(" · "),
    basisInSentence: !attempt,
    lead,
    figure,
    end,
    context: "",
    dates,
    conditions: [scope, conditions].filter(Boolean).join(" · "),
    partial: warning,
    notices,
  };
  // The original source stage remains authoritative for game access.
  const story: StudyStory = {
    heading,
    identity: row,
    value,
    unit,
    sample,
    conditions: [
      ...(q.minimums?.map(
        (m) =>
          "Minimum " +
          amount(m.minimum) +
          (m.stat === "games" ? " " : " total ") +
          floorLabels[m.stat],
      ) ?? []),
      conditions,
      warning,
    ]
      .filter(Boolean)
      .join(" · "),
    sentence: pool
      ? pool +
        " ranked, " +
        (order.order === "desc" ? "highest" : "lowest") +
        " first."
      : lead + figure + end,
    gameSample: { stage: q, games: x.games, dates, attempts: attempt },
  };
  const standalone = [
    x.name,
    heading,
    value,
    unit,
    sample,
    attempt,
    line.conditions,
    warning,
    ...notices,
  ]
    .filter(Boolean)
    .join(" · ");
  const caption = [x.name, c.label + " rank", scope, conditions]
    .filter(Boolean)
    .join(" · ");
  return { line, story, standalone, caption };
}
