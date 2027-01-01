import { validBand } from "../../api/searchEvidence";
import { metricLabels, type Metric } from "../../api/search";
import type { Clock, GameStage, StudyResult } from "../../api/study";
import { totalUnits, credits, creditNoun } from "../../api/metricTerms";
import { dateSpan, shortDate, validDate } from "../../lib/displayDates";
import { plural } from "../../lib/resultDisplay";
import type { Facts, Sample } from "./answer";
import { sampleCategory, type GroupAxis } from "./groupAxes";
import { continuedFirst, openingOrder } from "./rankIntent";
import { agePhrase } from "./studyWindow";
import { rateBasis } from "./outcome";

export function movingWindow(w?: Clock) {
  return w && (w.mode === "running" || w.mode === "rolling") ? w : undefined;
}

// A clock is selected before any age or post-selection filters. The dates
// of the games that survived are not necessarily the bounds of that clock.
export function windowDescription(w: Clock, filtered: boolean) {
  const unit =
    w.clock === "calendar"
      ? "day"
      : w.clock === "team"
        ? "team game"
        : filtered
          ? "qualifying game"
          : "game";
  const size = w.mode === "running" ? "Running" : w.size + "-" + unit;
  const title =
    w.mode === "running"
      ? "Running results"
      : filtered && (!w.clock || w.clock === "appearance")
        ? "Stretches of " + plural(w.size!, "qualifying game")
        : w.size === 1 && unit === "game"
          ? "Individual games"
          : size + " stretches";
  const age = agePhrase(w.min_age, w.max_age);
  return {
    title,
    rule: [
      title,
      w.reset === "season" && "Restart each season",
      w.reset === "career" && "From career debut",
      w.max_gap && "Restart after gaps over " + plural(w.max_gap, "day"),
    ]
      .filter(Boolean)
      .join(" · "),
    age:
      age &&
      (w.min_age == null && w.max_age != null
        ? "Age " + w.max_age + " or younger on game day"
        : "Count only games " + age),
  };
}

export function ending(x: Sample, w: Clock, partitioned = false) {
  if (!("keys" in x.row) || !x.dates || !x.games) return;
  const { keys, context: ctx, values } = x.row;
  const from = ctx.window_start,
    to = ctx.window_end;
  const slots = values.slots;
  const filtered = partitioned || w.after?.length || w.min_age || w.max_age;
  if (
    !keys.window ||
    typeof from !== "string" ||
    typeof to !== "string" ||
    !validDate(from) ||
    !validDate(to) ||
    from > x.dates[0] ||
    to < x.dates[1] ||
    (!filtered && (from !== x.dates[0] || to !== x.dates[1])) ||
    typeof slots !== "number" ||
    !Number.isSafeInteger(slots) ||
    slots < x.games ||
    (!filtered &&
      (!w.clock || w.clock === "appearance") &&
      slots !== x.games) ||
    (w.mode === "rolling" && (!w.size || w.size !== slots)) ||
    (w.mode === "running" && w.size != null)
  )
    return;
  return w.mode === "running" ? shortDate(to) : dateSpan(from, to);
}

export function ranges(
  b: NonNullable<GameStage["bands"]>[number],
  r: StudyResult,
) {
  const { cuts, stat } = b;
  if (
    !Object.hasOwn(metricLabels, stat) ||
    !cuts.length ||
    cuts.some((n, i) => !Number.isFinite(n) || (i > 0 && n <= cuts[i - 1]))
  )
    return;
  const title = metricLabels[stat as Metric].toLowerCase();
  const unit =
    totalUnits[stat] ??
    (stat === "minutes" ? "MIN" : metricLabels[stat as Metric]);
  // An inclusive integer display is safe only on countable whole credits.
  // Keep literal open edges for minutes and other continuous measurements.
  const integral =
    stat !== "minutes" && !!credits[stat] && cuts.every(Number.isSafeInteger);
  const labels = new Map<string, string>();
  labels.set("< " + cuts[0], integral ? "Under " + cuts[0] : "< " + cuts[0]);
  cuts.forEach((v, i) => {
    const next = cuts[i + 1];
    if (next == null) labels.set("≥ " + v, v + "+");
    else {
      const raw = v + " to < " + next;
      labels.set(
        raw,
        integral ? (v === next - 1 ? String(v) : v + "–" + (next - 1)) : raw,
      );
    }
  });
  // In older replies the group key itself described the interval. New
  // replies supply opaque keys in cut order. Neither uses row captions.
  const axes = r.stages.find((s) => s.name === r.view)?.band_keys;
  const axis = axes?.[b.id];
  if (axes && (!axis || !validBand(cuts, axis))) return;
  const intervals = [...labels.keys()];
  const keys = axis?.keys ?? intervals;
  if (keys.some((k, i) => labels.has(k) && intervals[i] !== k)) return;
  const bounds = new Map(keys.map((k, i) => [k, intervals[i]]));
  return {
    title,
    unit,
    labels: new Map(keys.map((k, i) => [k, labels.get(intervals[i])!])),
    bounds,
    stat,
  };
}

export function bandTitle(b: NonNullable<ReturnType<typeof ranges>>) {
  return (
    (b.stat === "pts" ? "scoring" : b.stat === "minutes" ? "minutes" : b.unit) +
    " range"
  );
}
export function bandName(
  x: Sample,
  key: string,
  band: NonNullable<ReturnType<typeof ranges>>,
) {
  const raw = x.groups[key];
  if (typeof raw !== "string" || !("keys" in x.row)) return;
  const value = band.labels.get(raw);
  if (raw === "Unknown") return "Unknown " + band.title;
  if (value == null) return;
  if (band.stat === "rest_advantage") {
    const interval = band.bounds.get(raw);
    if (interval === "< 0") return "Less rest";
    if (interval === "0 to < 1") return "Equal rest";
    if (interval === "≥ 1") return "More rest";
    return value + " days’ rest edge";
  }
  const label =
    band.stat === "minutes" ? value.replace(" to < ", " to under ") : value;
  return label + " " + band.unit;
}

// A study appends its band and window keys to the specified group axes.
// Resolve these from their definitions, not the user-chosen key or game ID.
export function sampleFields(a: Facts) {
  const { scope: q, source: r } = a;
  if (!q || !("kind" in q) || !("view" in r)) return;
  const clock = movingWindow(q.window);
  if (!clock && !q.bands?.length) return;
  const bands = new Map(q.bands?.map((b) => [b.id, ranges(b, r)]));
  const keys = [...a.by, ...bands.keys(), ...(clock ? ["window"] : [])];
  const label = (k: string) => {
    if (clock && k === "window")
      return clock.mode === "running" ? "end date" : "stretch";
    const b = bands.get(k);
    if (b) return bandTitle(b);
    if (k === "outcome") return a.period ? "final result" : "result";
    if (k === "period_result" && a.period) return a.period + " result";
  };
  const part = (x: Sample, k: string) => {
    if (clock && k === "window") {
      const date = ending(
        x,
        clock,
        !!bands.size || a.by.some((k) => k !== a.subject),
      );
      return date && (clock.mode === "running" ? "Through " + date : date);
    }
    const b = bands.get(k);
    if (b) return bandName(x, k, b);
  };
  const category = (x: Sample, k: string, partial = false) => {
    if (bands.has(k) || k === "window") return part(x, k);
    const segment = sampleCategory(a, x, k, partial);
    return segment && k === "opponent" ? "vs " + segment : segment;
  };
  return { keys, label, part, clock, bands, category };
}

// A running split may repeat the same credited games for several
// clock dates, and a page can contain just one split. Choose by source
// keys and the validated clock endpoints, never by matching values.
// samplesByAxis has already put these points in end-date order.
export function runningPage<T extends { x: Sample }>(
  points: T[],
  axes: string[],
  total: number,
) {
  const splits = new Map<string, Map<string, T>>();
  for (const point of points) {
    const { row, groups } = point.x;
    if (!("keys" in row) || typeof row.context.window_end !== "string") return;
    const key = JSON.stringify(axes.map((k) => groups[k]));
    const dates = splits.get(key) ?? new Map<string, T>();
    dates.set(row.context.window_end, point);
    splits.set(key, dates);
  }
  const page = points.length < total;
  const unit = axes.length ? "sample" : "date";
  const size = plural(total, unit);
  if (splits.size <= 1) {
    const ends = points.length > 3;
    const only = page && axes.length > 0;
    return {
      points: ends ? [points[0], points[points.length - 1]] : points,
      detail: [
        ends &&
          (page && !only
            ? "2 dates shown here, the first and last on this page"
            : only
              ? "First and last dates shown"
              : "First and last of " + size),
        only && "Only one split on this page",
        page && !axes.length && "More dates available",
      ]
        .filter(Boolean)
        .join(". "),
    };
  }
  const shown = [...splits.values()].slice(0, 3);
  const common = [...shown[0].keys()]
    .reverse()
    .find((day) => shown.every((dates) => dates.has(day)));
  return {
    points: shown.map((dates) =>
      common ? dates.get(common)! : [...dates.values()].at(-1)!,
    ),
    detail: [
      shown.length < splits.size &&
        shown.length + " of " + plural(splits.size, "split"),
      common
        ? "Last shared date" + (page ? " on this page" : "")
        : "Different dates · Last date for each split" +
          (page ? " on this page" : ""),
      !page && plural(total, "sample") + " in the table",
    ]
      .filter(Boolean)
      .join(". "),
  };
}

type Samples = GroupAxis & {
  frame: {
    denominator?: string;
    explanation?: string;
    clock?: Clock;
    fields?: string[];
    labels?: string[];
  };
};
// Reuse the same subject, ordered row, claim and evidence model as an
// opponent or month breakdown. Only disjoint ranges can share a total.
export function sampleAxis(a: Facts): Samples | undefined {
  const { scope: q, source: r, rows, subject } = a;
  const frame = sampleFields(a);
  if (
    !q ||
    !("kind" in q) ||
    !("view" in r) ||
    !frame ||
    !a.verifiedRows ||
    !a.generation ||
    !rows.length ||
    r.stages.length !== 1 ||
    r.stages[0].name !== r.view ||
    frame.keys.join() !== r.stages[0].keys.join() ||
    new Set(frame.keys).size !== frame.keys.length ||
    frame.bands.size !== (q.bands?.length ?? 0) ||
    [...frame.bands.values()].some((b) => !b) ||
    r.support ||
    r.drill != null ||
    q.subtotals?.length ||
    q.grid ||
    q.member ||
    q.opposed ||
    q.boundary ||
    !q.by?.includes(subject) ||
    new Set(q.by).size !== q.by.length ||
    q.shots ||
    q.period === "quarters" ||
    q.period === "halves" ||
    r.request.stages.length !== 1 ||
    (q.basis && q.basis !== "game") ||
    (a.rank &&
      (q.rank?.focus_id ||
        q.rank?.percentile ||
        q.rank?.weight ||
        q.rank?.within?.length)) ||
    rows.some(
      (x) =>
        x.groups[subject] !== x.id ||
        Object.keys(x.groups).length !== frame.keys.length ||
        frame.keys.some((k) => x.groups[k] == null) ||
        !("keys" in x.row) ||
        x.row.context.subtotal ||
        x.row.context.empty ||
        x.row.missing.length ||
        a.measures.some((m) => x.values[m.key].uncertain),
    )
  )
    return;
  const w = frame.clock;
  const fields = frame.keys.filter((k) => k !== subject && k !== "window");
  const labelsForFields = fields.map((k) => frame.label(k) ?? k);
  const parts = (x: Sample) => fields.map((k) => frame.category(x, k));
  if (w) {
    const running = w.mode === "running";
    const labels = [...labelsForFields, running ? "end date" : "stretch"];
    // Selection endpoints can differ from the credited games in a split.
    const name = (x: Sample) => {
      const date = ending(x, w, !!fields.length);
      const values = parts(x);
      if (!date || values.some((v) => !v)) return;
      return [...values, date].join(" · ");
    };
    if (rows.some((x) => !name(x))) return;
    const page =
      running && !a.rank && a.ids.length === 1 && rows.length < r.group_count;
    // A cumulative result is current through its own date. Put the
    // extent beside the season, before a reader sees the sample values.
    // Different splits can use the same date, so count rows in that case.
    const size = plural(r.group_count, fields.length ? "sample" : "date");
    const start = r.offset + 1,
      end = r.offset + rows.length;
    const extent =
      page &&
      (r.offset > 0 && end <= r.group_count
        ? (start === end ? "Row " + start : "Rows " + start + "–" + end) +
          " of " +
          size
        : "Table shows " + rows.length + " of " + size);
    const band = page && fields.length === 1 && frame.bands.get(fields[0]);
    const ranges =
      band &&
      band.labels.size <= 3 &&
      band.stat !== "rest_advantage" &&
      "Ranges · " +
        new Intl.ListFormat("en").format([...band.labels.values()]) +
        " " +
        band.unit;
    return {
      key: running && !fields.length ? "date" : "sample",
      caption: running
        ? !a.rank && rows.length < r.group_count
          ? "Through · This page"
          : "Through"
        : "Stretch",
      title: new Intl.ListFormat("en").format(labels),
      name,
      priority: (x) =>
        Date.parse(String("keys" in x.row && x.row.context.window_end)),
      frame: {
        clock: w,
        fields: frame.keys,
        labels,
        denominator:
          [
            extent,
            ranges,
            !running &&
              fields.length > 0 &&
              !rateBasis(a) &&
              "Only games in each split count",
          ]
            .filter(Boolean)
            .join(" · ") || undefined,
        explanation: running
          ? fields.length
            ? "Each split includes only its games through the listed date."
            : "Each figure includes the selected games through that date."
          : fields.length || !a.rank
            ? "Overlapping stretches can share games."
            : undefined,
      },
    };
  }
  if (q.window || !frame.bands.size || !q.bands?.length) return;
  // The row key, including every band, identifies the sample being
  // ranked. Never compare raw band indices or roll up subgroups.
  if (fields.length > 1 || q.period || a.rank) {
    const name = (x: Sample) => {
      const values = parts(x);
      if (values.every(Boolean)) return values.join(" · ");
    };
    if (rows.some((x) => !name(x))) return;
    return {
      key: "sample",
      title: new Intl.ListFormat("en").format(labelsForFields),
      caption: "Split",
      name,
      frame: { fields: frame.keys, labels: labelsForFields },
    };
  }
  if (q.by.length !== 1 || q.bands.length !== 1) return;
  const b = q.bands[0],
    bands = frame.bands.get(b.id);
  if (!bands || r.stages[0].keys.join() !== subject + "," + b.id) return;
  const { labels, unit, title } = bands;
  const name = (x: Sample) => {
    const raw = x.groups[b.id];
    if (typeof raw !== "string" || !("keys" in x.row)) return;
    return labels.get(raw);
  };
  const total =
    a.whole &&
    !a.rank &&
    !a.floors.length &&
    !a.having.length &&
    a.ids.length === 1 &&
    rows.reduce((s, x) => s + x.games!, 0);
  // Suppressions, missing records and pages can all remove a band.
  // Only a complete partition establishes a genuine zero.
  const stage = r.stages[0];
  const present = new Set(rows.map((x) => x.groups[b.id]));
  const exhaustive =
    total &&
    a.complete &&
    stage.complete &&
    stage.membership_complete &&
    stage.groups === rows.length &&
    stage.inputs === stage.groups &&
    stage.excluded &&
    Object.values(stage.excluded).every((v) => v === 0) &&
    !stage.additional_possible_groups &&
    present.size === rows.length &&
    rows.every(
      (x) => x.certain && x.id === a.ids[0] && name(x) != null && x.games! > 0,
    );
  const omitted = exhaustive
    ? [...labels.keys()].filter((k) => !present.has(k))
    : [];
  let denominator = total ? plural(total, "game") : undefined;
  if (omitted.length && denominator) {
    const noun = b.stat === "minutes" ? "minutes" : credits[b.stat];
    const only = rows.length === 1 && total && total > 1 && name(rows[0]);
    const range = only || (omitted.length === 1 && labels.get(omitted[0]));
    if (noun && range) {
      const interval = range
        .replace(/^(?:Under|<) /, "under ")
        .replace(" to < ", " to under ");
      const quantity = interval + " " + creditNoun(noun, Number(interval));
      denominator = only
        ? quantity + " in all " + denominator
        : denominator +
          " · None " +
          (interval.startsWith("under ") && b.stat === "minutes"
            ? ""
            : "with ") +
          quantity;
    } else denominator += " · Only ranges with games are shown";
  }
  return {
    key: "range",
    caption: unit,
    title,
    name,
    priority: (x) => [...labels.keys()].indexOf(String(x.groups[b.id])),
    frame: { denominator },
  };
}
export function rankedAxis(a: Facts, axis: GroupAxis) {
  const verified = openingOrder(a);
  if (
    !verified ||
    (verified.tied !== verified.leaders.length && !continuedFirst(a, verified))
  )
    return;
  const points = [];
  for (const x of verified.sorted) {
    const label = axis.name(x);
    if (!label) return;
    points.push({ x, label });
  }
  if (new Set(points.map((p) => p.label)).size !== points.length) return;
  return { points, leaders: points.slice(0, verified.tied) };
}

// A running result has one endpoint per subject and date. Counting those
// rows as dates exaggerates the number of games. Choose the latest result
// only from a complete, unranked window, never the last row of a page.
export function runningPreview(a: Facts) {
  const q = a.scope;
  if (
    !q ||
    !("kind" in q) ||
    q.window?.mode !== "running" ||
    q.bands?.length ||
    a.rank ||
    !a.complete ||
    !a.whole ||
    a.source.drill != null ||
    a.by.length !== 1 ||
    a.by[0] !== a.subject ||
    a.ids.length < 2 ||
    a.ids.length > 4 ||
    a.rows.length <= a.ids.length
  )
    return;
  const last = new Map<number, { date: string; x: Sample }>();
  const keys = new Set<string>(),
    dates = new Set<string>();
  for (const x of a.rows) {
    if (
      !x.id ||
      !a.ids.includes(x.id) ||
      !("keys" in x.row) ||
      !ending(x, q.window)
    )
      return;
    const date = String(x.row.context.window_end);
    const key = x.id + " " + date;
    if (keys.has(key)) return;
    keys.add(key);
    dates.add(date);
    if ((last.get(x.id)?.date ?? "") < date) last.set(x.id, { date, x });
  }
  if (last.size !== a.ids.length) return;
  const rows = a.ids.map((id) => last.get(id)!.x);
  const unit = a.measures.every((c) => c.basis === "total")
    ? "total"
    : a.measures.every((c) => c.basis === "average")
      ? "average"
      : "result";
  return {
    rows,
    label:
      "Latest " +
      unit +
      " per " +
      a.subject +
      " · " +
      rows.length +
      " shown out of " +
      plural(a.rows.length, "result") +
      " across " +
      plural(dates.size, "date"),
  };
}
