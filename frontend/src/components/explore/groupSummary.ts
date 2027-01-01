import { bounds } from "../../lib/studyDisplay";
import { summaryMark } from "./summaryMark";
import { shootingPhrase } from "./gameScope";
import { boxCount, boxAverage, shot } from "./linePhrase";
import { annotation, tagged } from "../../api/notes";
import { seasonLabel } from "../../lib/displayDates";
import { timeLabel } from "../../lib/groupDisplay";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import { describeStep, sampleKeys } from "../../lib/search";
import { testLabel } from "../../lib/studies";
import { summaryStat } from "../../lib/summaryTerms";
import { floorLabels, tiedCutoff } from "../../lib/statLines";
import { plural } from "../../lib/resultDisplay";
import { splitCategory } from "./groupAxes";
import { validPage } from "./answerField";
import { competition, openingPositions } from "./rankIntent";
import type { Facts, Sample } from "./answer";

// The active page need not be in rank or calendar order. A visible
// first row alone cannot establish a leader.
export function summaryOrder(a: Facts, time?: string) {
  if (a.rank) {
    const active = openingPositions(a);
    if (
      !active ||
      !a.rankingBy ||
      active.some((p) => !p.certain || !p.tiesCertain) ||
      !competition(active, a.rankingBy, a.source.has_more)
    )
      return;
    return active.map((p) => p.x);
  }
  return time
    ? [...a.rows].sort((x, y) =>
        String(x.groups[time]).localeCompare(String(y.groups[time])),
      )
    : a.rows;
}

// A team ranked by its highest player PPG, a monthly qualifying count
// and a split of weighted percentages all reduce the same way. The
// displayed population is the final key; volume describes its inputs.
export function groupSummary(a: Facts) {
  const terms = a.outputs?.summary,
    r = a.source;
  if (
    !terms ||
    !("view" in r) ||
    !a.generation ||
    !a.uniqueDrills ||
    r.drill != null ||
    r.support ||
    !a.rows.length ||
    !validPage(a) ||
    a.frequency ||
    a.reduction ||
    a.pool
  )
    return;
  const { source: s, stage: t, over, axis, record, count, field } = terms;
  const [start, summary] = r.stages;
  const rank = t.rank,
    by = sampleKeys(s);
  // Membership, order, and each measure have separate proofs. An
  // interval on a supporting column must not suppress an exact leader.
  const limited = !a.complete;
  if (
    limited &&
    (!rank ||
      record ||
      !a.whole ||
      r.complete !== false ||
      r.rank_complete !== true ||
      summary?.complete !== false ||
      summary.rank_complete !== true ||
      r.withheld?.length ||
      r.possible_entrants?.length ||
      [r, ...r.stages].some(
        (x) => !x.membership_complete || x.additional_possible_groups !== 0,
      ))
  )
    return;
  if (
    t.by.length !== 1 ||
    t.having?.length ||
    t.count_empty ||
    rank?.percentile ||
    rank?.focus_id ||
    rank?.within?.length ||
    rank?.weight ||
    r.stages.length !== 2 ||
    start.name !== s.name ||
    summary.name !== t.name ||
    start.keys.join() !== by.join() ||
    summary.keys.join() !== axis ||
    summary.parents?.join() !== s.name ||
    summary.groups !== r.group_count ||
    (!limited && !summary.complete) ||
    (!limited &&
      !start.complete &&
      !r.notes.some(
        (n) =>
          tagged(r, n, "settled_stage") && annotation(r, n)?.key === s.name,
      )) ||
    s.game_ids?.length ||
    s.player_ids?.length ||
    s.opponent_ids?.length ||
    (s.team_ids?.length && axis !== "team") ||
    s.start_date ||
    s.end_date ||
    !t.metrics.every((m) => field(m.id)) ||
    (t.compute?.length && !record) ||
    !a.measures.length ||
    s.minimums?.some(
      (m) => m.by.length !== by.length || !by.every((k) => m.by.includes(k)),
    ) ||
    s.having?.some(
      (t) => typeof t.value !== "number" || !summaryStat(s, t.column),
    )
  )
    return;
  const keys = new Set<unknown>(),
    names = new Map<number, string>(),
    full = new Map<number, string>();
  const time = axis === "month" || axis === "season";
  let total = 0;
  const intervals = new Map<
    Sample,
    { key: string; label: string; text: string }
  >();
  const possible = (x: Sample, key: string) => {
    const item = intervals.get(x);
    return item?.key === key ? item.text : undefined;
  };
  for (const x of a.rows) {
    const g = x.groups[axis],
      row = x.row;
    if (!("keys" in row)) return;
    if (limited && !x.certain) {
      const e = row.evidence;
      const [key] = e.uncertain_measures;
      const m = a.measures.find((c) => c.key === key),
        col = r.columns[key],
        v = x.values[key];
      if (
        !e.eligibility_complete ||
        !e.membership_complete ||
        e.outcomes?.length ||
        e.uncertain_measures.length !== 1 ||
        !col ||
        !m ||
        !v?.range ||
        v.raw != null ||
        v.range[0] >= v.range[1] ||
        key === rank?.column ||
        key === count ||
        e.rate_ranges?.[key]?.some(Boolean)
      )
        return;
      intervals.set(x, {
        key,
        label: m.label,
        text: "Possible " + bounds([...v.range], col.unit, col.precision),
      });
    }
    if (
      (!x.certain && !intervals.has(x)) ||
      Object.keys(x.groups).length !== 1 ||
      keys.has(g) ||
      row.context.empty ||
      row.missing.length ||
      Object.keys(row.evidence.value_ranges).some((k) => !possible(x, k)) ||
      a.measures.some(
        (m) =>
          !possible(x, m.key) &&
          (x.values[m.key]?.uncertain ||
            !Number.isFinite(x.values[m.key]?.raw)),
      ) ||
      (record && !record.verified(row))
    )
      return;
    keys.add(g);
    let label: string | undefined;
    if ((axis === "team" || axis === "opponent") && typeof g === "number") {
      if (axis === "team" && s.team_ids?.length && !s.team_ids.includes(g))
        return;
      label = studyTeam(g, s);
      if (label !== row.labels[axis] || !label) return;
      full.set(x.drill, teamSubject(g, label, s));
    } else if (time && typeof g === "string") {
      label = timeLabel(axis, g);
      if (label === g) return;
    } else label = splitCategory(axis, g);
    if (!label) return;
    names.set(x.drill, label);
    if (count) {
      const n = row.values[count];
      if (typeof n !== "number" || !Number.isSafeInteger(n) || n < 1) return;
      total += n;
    }
  }
  if (
    count &&
    (total > start.groups || (!t.rank && a.whole && total !== start.groups))
  )
    return;
  if (limited && !intervals.size) return;
  const order = summaryOrder(a, time ? axis : undefined);
  if (!order) return;
  const caption =
    axis === "outcome" ? "Result" : axis[0].toUpperCase() + axis.slice(1);
  const dimension = caption.toLowerCase();
  const lead = order[0],
    primary = a.measures[0];
  const notices = limited
    ? a.notices.filter(
        (n) =>
          !tagged(r, n, "marked_values") &&
          !(
            tagged(r, n, "unresolved_stage") && annotation(r, n)?.key === s.name
          ),
      )
    : a.notices;
  const uncertainty =
    limited &&
    [
      "Ranks confirmed",
      [...new Set([...intervals.values()].map((x) => x.label))].join(", ") +
        " may change for " +
        plural(intervals.size, dimension),
      start.excluded.unresolved &&
        plural(start.excluded.unresolved, "unresolved record"),
    ]
      .filter(Boolean)
      .join(" · ");
  const op = field(primary.key)?.source?.op;
  const implicitDirection =
    rank &&
    primary.key === rank.column &&
    (rank.order === "asc" ? op === "min" : op === "max");
  const scopes = s.minimums?.map((m) =>
    plural(m.minimum, floorLabels[m.stat].slice(0, -1)),
  );
  const scope = [
    seasonLabel(s),
    ...(s.steps ?? []).map((step) =>
      describeStep(step, r.identities, undefined, s.subject === "team"),
    ),
    scopes?.length
      ? "Minimum " +
        new Intl.ListFormat("en").format(scopes) +
        " per " +
        over +
        (axis === "team"
          ? " on that team"
          : axis === "outcome"
            ? " in wins or in losses"
            : " in each " + dimension)
      : undefined,
    ...(s.having ?? []).map((t) =>
      testLabel(t, { [t.column]: summaryStat(s, t.column)! }, s),
    ),
    uncertainty,
    ...t.metrics.map((m) => field(m.id)?.method),
    rank
      ? [
          !implicitDirection &&
            (rank.order === "desc" ? "Highest first" : "Lowest first"),
          rank.top && tiedCutoff(rank.top),
        ]
          .filter(Boolean)
          .join(" · ")
      : "",
  ].filter((v): v is string => !!v);
  const header = rank
    ? primary.label + " by " + dimension
    : record
      ? "Record and win %"
      : (s.having?.length || s.minimums?.length
          ? "Qualifying " + over + "s"
          : "Results") +
        " by " +
        dimension;
  const rec = (x: Sample) =>
    record && "keys" in x.row
      ? x.row.values[record.win] + "–" + x.row.values[record.loss]
      : undefined;
  const who = (x: Sample) => full.get(x.drill) ?? names.get(x.drill)!;
  const tied = lead.row.tied ?? 0;
  const leaders = rank ? order.filter((x) => x.row.rank === 1) : [];
  const first = tied === 1 && leaders.length === 1 ? lead : undefined;
  const marked = (x: Sample, key: string) =>
    "keys" in x.row ? summaryMark(r, x.row, key) : undefined;
  const mark = first ? marked(first, primary.key) : undefined;
  const fieldSize =
    axis === "team" &&
    summary.inputs > 1 &&
    summary.inputs === r.group_count + (summary.excluded.below_cutoff ?? 0) &&
    !summary.excluded.undefined_rank
      ? summary.inputs
      : undefined;
  const tag = rank
    ? tied > 1
      ? plural(tied, dimension) + " tied for first"
      : fieldSize
        ? "First of " + plural(fieldSize, "team")
        : "First place"
    : undefined;
  const basis =
    first &&
    (record
      ? rec(first)
      : a.measures
          .slice(1, 3)
          .map((m) => {
            const v = possible(first, m.key) ?? first.values[m.key].text;
            return m.key === count
              ? v + " " + m.label.toLowerCase()
              : m.label + " " + v;
          })
          .join(" · "));
  const conclusion = () => {
    if (first && mark) {
      const stat = field(primary.key)?.stat;
      if (mark.axis === "player" && mark.tied === 1 && mark.games && stat) {
        const { raw, text } = first.values[primary.key],
          { metric, calculation } = stat;
        const action =
          calculation === "total"
            ? boxCount(metric, raw)
            : calculation === "average"
              ? boxAverage(metric, text)
              : calculation === "rate"
                ? shot[metric]
                  ? { verb: " shot ", figure: text + " " + shot[metric] }
                  : shootingPhrase(metric, text, "rate")
                : undefined;
        if (action)
          return (
            mark.names +
            action.verb +
            action.figure +
            " in " +
            plural(mark.games, "game") +
            "."
          );
      }
      return mark.text;
    }
    if (rank || !a.whole || order.length < 2 || !count) return;
    if (over === "player" && axis === "outcome")
      return "A player can qualify in both wins and losses.";
    if (
      time &&
      (over === "player" || over === "team") &&
      (s.minimums?.length || s.having?.length)
    ) {
      const totals = order.map((x) =>
        "keys" in x.row ? Number(x.row.values[count]) : 0,
      );
      const lo = Math.min(...totals),
        hi = Math.max(...totals);
      return (
        (lo === hi ? "" : lo + " to ") +
        plural(hi, over) +
        " qualified in each of the " +
        plural(order.length, dimension) +
        " listed."
      );
    }
  };
  const story = conclusion();
  const line = (n: number) =>
    n < r.group_count
      ? "Showing " + n + " of " + plural(r.group_count, dimension)
      : "";
  const standalone = [header, ...scope, ...notices].join(" · ");
  const splits = {
    category: dimension,
    by: dimension,
    caption,
    names,
    parts: names,
    guide: "",
    peer: undefined,
  };
  return {
    tag,
    club: undefined,
    possible,
    notices,
    first,
    basis,
    mark,
    marked,
    ranked: !!rank,
    supporting: (key: string) => !!rank && key !== rank.column,
    story,
    order,
    rec,
    leaders,
    who,
    record,
    listing: {
      heading: header,
      line,
      scope,
      standalone,
      splits,
      chart:
        a.whole && order.length > 1 && order.length <= 32 ? order : undefined,
      featured: undefined,
      drills: undefined,
    },
  };
}
