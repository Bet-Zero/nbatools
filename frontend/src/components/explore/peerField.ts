import { clubName, periodPhrase } from "./gameScope";
import { dateSpan } from "../../lib/displayDates";
import { ratioEvidence } from "../../lib/creditRatio";
import { percentileMethod } from "../../lib/studies";
import { linkedVolume } from "./linkedMetrics";
import type { Facts, Sample } from "./answer";
import { tagged, notice } from "../../api/notes";
import { sideOrder } from "../../lib/splitDifference";
import { sampleCount, surname } from "./split";
import { scopeParts } from "./answerScope";
import { plural } from "../../lib/resultDisplay";
import type { groupCredits } from "./rankInterval";

// Percentiles are derived from the field before focus or cutoff. A
// weight affects a percentile, never the statistic that sets a rank.
export function percentileReadings(
  a: Facts,
  subjects: Sample[],
  size?: number,
) {
  const r = a.source,
    q = a.scope,
    rank = a.rankingBy;
  if (!("view" in r) || !q || !("kind" in q) || !q.rank?.percentile || !rank)
    return;
  const weight = q.rank.weight;
  const col = r.columns.percentile;
  if (
    col?.unit !== "fraction" ||
    col.dimension !== "percentile:" + rank.key ||
    col.denominator !== (weight ?? "equal") ||
    (weight && !r.columns[weight])
  )
    return;
  const fieldSizes = new Map<string, number>();
  for (const x of subjects) {
    if (!("keys" in x.row)) return;
    const row = x.row,
      { rank: place, tied } = row,
      e = row.evidence;
    const v = x.values.percentile,
      p = v?.raw;
    if (
      !x.certain ||
      !place ||
      !tied ||
      !e.position_complete ||
      !e.ties_complete ||
      e.verified_rank !== place ||
      e.verified_tied !== tied ||
      !v ||
      v.uncertain ||
      v.missing ||
      v.range ||
      p == null ||
      !Number.isFinite(p) ||
      p < 0 ||
      p > 1 ||
      row.missing?.includes("percentile") ||
      e.uncertain_measures?.includes("percentile")
    )
      return;
    const n = e.peer_count ?? size;
    if (n != null) {
      const peer = JSON.stringify(rank.within.map((k) => x.groups[k]));
      if (
        !Number.isSafeInteger(n) ||
        n < place + tied - 1 ||
        (size != null && n !== size) ||
        (fieldSizes.has(peer) && fieldSizes.get(peer) !== n)
      )
        return;
      fieldSizes.set(peer, n);
    }
    if (weight) {
      const w = row.values[weight];
      if (
        typeof w !== "number" ||
        !Number.isFinite(w) ||
        w < 0 ||
        row.missing.includes(weight) ||
        e.uncertain_measures.includes(weight) ||
        e.value_ranges[weight]
      )
        return;
    } else if (
      n != null &&
      Math.abs(p - (1 - (place - 1 + tied / 2) / n)) > 1e-12
    )
      return;
  }
  const method = percentileMethod(q.rank);
  return {
    method,
    label: (x: Sample) => "Percentile " + x.values.percentile.text,
    context: [
      method,
      rank.order === "asc" && "Lower values earn higher percentiles.",
    ]
      .filter(Boolean)
      .join(" · "),
  };
}

export function rankVolume(c: Facts["measures"][number], x: Sample) {
  const v = x.values[c.key],
    inputs = v?.inputs;
  if (!v || v.uncertain || v.raw == null) return;
  if (c.quotient) {
    if (inputs?.[0] == null || inputs[1] == null) return;
    return ratioEvidence(c.quotient, inputs[0], inputs[1], true);
  }
  if (c.basis === "fraction")
    return linkedVolume(
      c.metric,
      inputs?.map((v) => v ?? null),
      v.raw,
      x.games!,
    );
  return "";
}

// Compare verified positions, not percentages from unequal peer groups.
function placementStory(a: Facts, rows: Sample[]) {
  const key = a.rankingBy?.within[0];
  if (!key || rows.length < 2 || rows.some((x) => !x.row.rank || !x.row.tied))
    return;
  const best = Math.min(...rows.map((x) => x.row.rank!));
  const leads = rows.filter((x) => x.row.rank === best);
  const owner =
    a.subject === "team"
      ? clubName(rows[0].name).replace(/^the /, "The ")
      : surname(rows[0].name) || rows[0].name;
  if (
    leads.length === rows.length &&
    best === 1 &&
    rows.every((x) => x.row.tied === 1)
  ) {
    if (
      key === "venue" &&
      rows.length === 2 &&
      rows.every((x) => x.groups.venue !== "neutral")
    )
      return owner + " ranked first both at home and on the road.";
    if (key === "outcome")
      return owner + " ranked first in both wins and losses.";
  }
  if (leads.length !== 1) return;
  const x = leads[0],
    v = x.groups[key];
  const place =
    best === 1
      ? x.row.tied! > 1
        ? " tied for first"
        : " ranked first"
      : " ranked highest";
  if (
    key === "period" &&
    typeof v === "string" &&
    ["Q1", "Q2", "Q3", "Q4", "H1", "H2"].includes(v)
  )
    return (
      owner +
      place +
      periodPhrase(v as Parameters<typeof periodPhrase>[0]) +
      "."
    );
  if (
    key === "venue" &&
    rows.length === 2 &&
    rows.every((x) => x.groups.venue !== "neutral")
  )
    return (
      owner +
      (best === 1 ? place : " ranked higher") +
      (v === "home" ? " at home." : " on the road.")
    );
  if (key === "outcome")
    return (
      owner +
      (best === 1 ? place : " ranked higher") +
      (v === "W" ? " in wins." : " in losses.")
    );
}

// A focus is selected after the engine ranks the wider population.
// Never use the number of displayed groups as the field size.
export function focusedFields(
  a: Facts,
  entry: ReturnType<typeof groupCredits>,
  axis: string,
  percentile?: ReturnType<typeof percentileReadings>,
) {
  const { source: r, scope: q, rankingBy: rank, subject, ordered: samples } = a;
  if (
    !("view" in r) ||
    !q ||
    !("kind" in q) ||
    !rank ||
    !q.rank?.focus_id ||
    q.rank.top ||
    !a.whole ||
    !a.uniqueDrills ||
    !samples.length ||
    r.withheld?.length ||
    r.additional_possible_groups ||
    r.possible_entrants?.length ||
    r.stages[0]?.excluded.withheld_subjects ||
    new Set(samples.map((x) => entry.get(x).when)).size !== samples.length
  )
    return;
  const c = rank.measure;
  // The table stays in wire order. Apply the ordinary home/road and
  // win/loss conventions to the card and chart only, after validating it.
  const key = rank.within[0];
  const order = rank.within.length === 1 && sideOrder(key);
  const ordered =
    order && samples.every((x) => order.includes(String(x.groups[key])))
      ? [...samples].sort(
          (a, b) =>
            order.indexOf(String(a.groups[key])) -
            order.indexOf(String(b.groups[key])),
        )
      : samples;
  for (const x of ordered) {
    if (
      !("keys" in x.row) ||
      !x.certain ||
      x.id !== q.rank.focus_id ||
      x.name !== ordered[0].name ||
      !x.row.rank ||
      !x.row.tied ||
      !Number.isSafeInteger(x.row.rank) ||
      !Number.isSafeInteger(x.row.tied) ||
      x.row.rank < 1 ||
      x.row.tied < 1 ||
      !x.row.evidence.position_complete ||
      !x.row.evidence.ties_complete ||
      x.row.rank !== x.row.evidence.verified_rank ||
      x.row.tied !== x.row.evidence.verified_tied ||
      x.values[c.key].raw == null ||
      x.values[c.key].uncertain ||
      x.row.evidence.uncertain_measures.length ||
      Object.keys(x.row.evidence.value_ranges).length ||
      x.row.missing.length
    )
      return;
    const n = x.row.evidence.peer_count;
    if (
      n != null &&
      (!Number.isSafeInteger(n) ||
        x.row.rank + x.row.tied - 1 > n ||
        n > r.stages[0].inputs)
    )
      return;
  }
  const first = ordered[0],
    heading = c.label + " rank by " + axis;
  const position = (x: Sample) => (x.row.tied! > 1 ? "T-" : "#") + x.row.rank;
  function field(x: Sample) {
    if (!("keys" in x.row)) return;
    const n = x.row.evidence.peer_count;
    return n && "of " + plural(n, subject);
  }
  const entries = ordered.slice(0, 4).map((x) => ({
    x,
    group: entry.get(x).when,
    dates: x.dates && dateSpan(...x.dates),
    value: position(x),
    unit: field(x) || "",
    figure:
      x.values[c.key].text + (c.basis === "fraction" ? "" : " " + c.label),
    volume: rankVolume(c, x),
    basis: [sampleCount(x.games!, "games"), percentile?.label(x)]
      .filter(Boolean)
      .join(" · "),
  }));
  const context = [
    ...scopeParts(
      a,
      axis === "quarter" || axis === "half" ? "perPeriod" : "all",
    ),
    rank.order === "asc" ? "Lowest first" : "Highest first",
    percentile?.context,
    ordered.length > 4 && "Showing 4 of " + ordered.length,
  ]
    .filter(Boolean)
    .join(" · ");
  const stage = r.stages[0];
  const omitted = stage.excluded.unresolved;
  const identified = (n: { count?: number }) => n.count === omitted;
  // Only the engine's own count, for this ranking, can replace the
  // general exclusion. Never assign missing records to a specific player.
  const settled =
    !r.complete &&
    !q.period &&
    (!q.basis || q.basis === "game") &&
    r.stages.length === 1 &&
    r.membership_complete &&
    r.rank_complete &&
    stage.name === r.view &&
    stage.membership_complete &&
    stage.rank_complete &&
    Number.isSafeInteger(omitted) &&
    omitted > 0 &&
    notice(stage, "excluded_support", identified) &&
    notice(r, "excluded_support", identified);
  const warning = settled
    ? plural(omitted, "unresolved " + subject + "-game record") +
      " in the field cannot change the shown ranks or figures."
    : !r.complete
      ? "Shown ranks confirmed. Other results may change."
      : "";
  const notices = a.notices.filter(
    (n) =>
      n !== settled &&
      !tagged(r, n, "marked_values", "individual_rank", "percentile"),
  );
  const title = first.name + " · " + heading;
  return {
    entry,
    heading: title,
    tag: heading,
    actor: first,
    entries,
    context,
    classicContext: context,
    warning,
    notices,
    standalone: [title, context, warning, ...notices]
      .filter(Boolean)
      .join(" · "),
    game: false,
    story: placementStory(a, ordered),
    runner: undefined,
    condition: undefined,
    partial: undefined,
    credits: "",
    unit: c.label,
    tied: undefined,
    date: undefined,
    chart:
      ordered.length > 1 && ordered.length <= 16
        ? ordered.map((x) => ({
            x,
            label: entry.get(x).when + " · " + position(x),
          }))
        : undefined,
  };
}
