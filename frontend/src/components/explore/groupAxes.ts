import { postseason } from "./postseason";
import { described } from "./answerMeasures";
import { playerName } from "../../lib/search";
import { studyTeam } from "../../lib/studyTeams";
import { timeLabel } from "../../lib/groupDisplay";
import { groupSeason, validDate } from "../../lib/displayDates";
import { periodsFor } from "./appearance";
import type { Facts, Sample } from "./answer";
import {
  consistentPeriods,
  matchingRecord,
  outcomeLabel,
  recordPair,
} from "./outcome";
import { attemptsLabel } from "./linePhrase";
import { matchupStat } from "../../lib/search";

export type GroupAxis = {
  key:
    | "team"
    | "round"
    | "series"
    | "quarter"
    | "half"
    | "result"
    | "split"
    | "conference"
    | "position"
    | "division"
    | "decade"
    | "sample"
    | "date"
    | "range";
  title: string;
  caption: string;
  order?: readonly string[];
  name: (x: Sample, brief?: boolean) => string | undefined;
  priority?: (x: Sample) => number;
  peer?: string;
  categories?: string[];
};

type Category = { key: string; title: string; labels: Record<string, string> };

// Unlike a straight two-sided split, no two cells in a crossed breakdown
// are automatic operands. Keep every dimension on the cell, even when the
// other side of one of them is empty. Order the labels, never the request.
export function splitAxes(a: Facts, field = false): GroupAxis | undefined {
  const { scope: q, by, subject } = a;
  if (
    !q ||
    (a.rank ? !field || a.purpose !== "ranking" : a.purpose !== "breakdown") ||
    !by.includes(subject) ||
    new Set(by).size !== by.length ||
    ("kind" in q &&
      q.compute?.length &&
      !a.reduction &&
      !a.measures.every(described))
  )
    return;
  const axes: Category[] = [];
  // An appearance can contribute to several periods. Keep the clock
  // attached to every result and never sum the GP column over periods.
  const clocks = periodsFor(a.period);
  if (clocks) {
    if (!("kind" in q) || !by.includes("period")) return;
    axes.push({
      key: "period",
      title: a.period === "quarters" ? "quarter" : "half",
      labels: Object.fromEntries(clocks.map((p) => [p, p])),
    });
  }
  if (by.includes("period_result") && a.period)
    axes.push({
      key: "period_result",
      title: clocks ? "period result" : a.period + " result",
      labels: { W: "won", T: "tied", L: "lost" },
    });
  // A verified grouping can also be crossed with a venue,
  // outcome or participation state. Keep each observed cell, including
  // an unmatched sample. The regular one-axis path still owns gaps.
  const keyed = by.filter((k) => k !== subject && groupedCategory(k));
  if (
    keyed.length &&
    (by.length > 2 || ("calculation" in q && q.split_by_player))
  ) {
    for (const key of keyed) {
      const values = new Map<string, string>();
      const priority = new Map<string, number>();
      for (const x of a.rows) {
        const label = sampleCategory(a, x, key, !a.source.complete);
        if (!label) return;
        const value = String(x.groups[key]);
        if (values.has(value) && values.get(value) !== label) return;
        values.set(value, label);
        if (key === "round" || key === "series")
          priority.set(value, postseason(a, x, key)!.order);
      }
      axes.push({
        key,
        title: key,
        labels: Object.fromEntries(
          [...values].sort(
            ([a], [b]) =>
              (priority.get(a) ?? 0) - (priority.get(b) ?? 0) ||
              a.localeCompare(b),
          ),
        ),
      });
    }
  }
  if (by.includes("venue"))
    axes.push({
      key: "venue",
      title: "venue",
      labels: { home: "Home", away: "Road", neutral: "Neutral" },
    });
  if (by.includes("role") && subject === "player")
    axes.push({
      key: "role",
      title: "role",
      labels: { starter: "Starter", bench: "Bench" },
    });
  if (by.includes("outcome"))
    axes.push({
      key: "outcome",
      title: a.period ? "final result" : "result",
      labels: a.period
        ? { W: "Final W", L: "Final L" }
        : { W: "Wins", L: "Losses" },
    });
  if (!axes.length || axes.length + 1 !== by.length) return;
  const categories = axes.map((d) => d.title);
  const title = new Intl.ListFormat("en").format(
    clocks && by.includes("period_result")
      ? [categories[0] + " result", ...categories.slice(2)]
      : categories,
  );
  const id = "calculation" in q ? q.split_by_player : undefined;
  const peer = id ? playerName(a.identities, id) : undefined;
  if (id) {
    if (
      ("calculation" in q && q.split_difference) ||
      !peer ||
      (a.subject === "player" && a.ids.includes(id))
    )
      return;
    axes.push({
      key: "presence",
      title: "presence",
      labels: { with: "With", without: "Without" },
    });
  }
  if (axes.length < 2 && !field && !a.reduction) return;
  const order = axes.map(({ labels }) => Object.keys(labels));
  return {
    key: "split",
    categories,
    title,
    caption: "Split",
    peer,
    name: (x, brief = false) => {
      if (
        x.groups[subject] !== x.id ||
        Object.keys(x.groups).length !== axes.length + 1
      )
        return;
      const parts = [];
      for (const { key, labels } of axes) {
        const value = x.groups[key];
        if (value == null || !Object.hasOwn(labels, value)) return;
        parts.push(
          (key === "period_result" && !clocks
            ? a.period + " "
            : key === "opponent" && a.rank
              ? "vs "
              : "") +
            labels[value] +
            (key === "presence" && !brief ? " " + peer : ""),
        );
      }
      return parts.join(" · ");
    },
    priority: (x) =>
      axes.reduce(
        (rank, { key }, i) =>
          rank * order[i].length + order[i].indexOf(String(x.groups[key])),
        0,
      ),
  };
}

// Interpret the typed group key, never a display label that can include
// technical game identifiers. The same qualifier belongs next to the name
// in a ranked pair, a plain breakdown and their evidence.
// An interval may still have a known calendar key when its first or
// last qualifying date is uncertain. Check every possible endpoint.
function categoryDates(x: Sample) {
  if (x.dates) return x.dates;
  const row = x.row;
  if (!("keys" in row)) return;
  const dates: string[] = [];
  for (const k of ["first_date", "last_date"]) {
    const pair = row.evidence.value_ranges[k];
    const possible = row.evidence.uncertain_measures.includes(k);
    const edges = possible ? pair : [row.values[k], row.values[k]];
    if (
      !edges ||
      edges.length !== 2 ||
      !validDate(edges[0]) ||
      !validDate(edges[1]) ||
      edges[0] > edges[1]
    )
      return;
    dates.push(edges[0], edges[1]);
  }
  if (dates[0] > dates[3]) return;
  return [dates[0], dates[3]] as const;
}
export function sampleCategory(
  a: Facts,
  x: Sample,
  key: string,
  uncertainDates = false,
) {
  const value = x.groups[key];
  if (!a.scope) return;
  if (key === "team" || key === "opponent") {
    if (typeof value !== "number") return;
    if (key === "team" && x.art.teamId != null) {
      if (x.art.teamId !== value) return;
      if (x.art.team) return x.art.team;
    }
    return studyTeam(value, a.scope);
  }
  if (typeof value !== "string" || !value) return;
  if (a.period && key === "period_result") {
    if (value !== "W" && value !== "L" && value !== "T") return;
    return a.period + " " + { W: "won", L: "lost", T: "tied" }[value];
  }
  if (a.period && key === "outcome")
    return value === "W" || value === "L" ? "Final " + value : undefined;
  const dates = uncertainDates ? categoryDates(x) : x.dates;
  if (key === "season")
    return dates && groupSeason(a.scope, value, ...dates) === value
      ? timeLabel(key, value)
      : undefined;
  if (key === "month")
    return /^\d{4}-(?:0[1-9]|1[012])$/.test(value) &&
      dates?.every((d) => d.startsWith(value + "-"))
      ? timeLabel(key, value)
      : undefined;
  if (key === "round" || key === "series") return postseason(a, x, key)?.label;
  if (key === "decade")
    return /^(?:19|20)\d0s$/.test(value) ? value : undefined;
  if (key === "conference")
    return value === "West" || value === "East" ? value : undefined;
  if (key === "position" || key === "division")
    return /^[A-Za-z][A-Za-z -]*$/.test(value) ? value : undefined;
  return splitCategory(key, value);
}

export function splitCategory(key: string, value: unknown) {
  if (key === "outcome")
    return value === "W" ? "Wins" : value === "L" ? "Losses" : undefined;
  if (key === "role")
    return value === "starter"
      ? "Starter"
      : value === "bench"
        ? "Bench"
        : undefined;
  if (key === "venue")
    return value === "home"
      ? "Home"
      : value === "away"
        ? "Road"
        : value === "neutral"
          ? "Neutral"
          : undefined;
}
function groupedCategory(key: string) {
  return [
    "team",
    "round",
    "series",
    "conference",
    "division",
    "decade",
    "position",
    "month",
    "season",
    "opponent",
  ].includes(key);
}
function categoryAxis(a: Facts): GroupAxis | undefined {
  if (
    a.rank ||
    a.purpose !== "breakdown" ||
    a.by.length !== 2 ||
    !a.by.includes(a.subject)
  )
    return;
  const key = a.by.find((k) => k !== a.subject);
  if (
    key !== "team" &&
    key !== "series" &&
    key !== "round" &&
    key !== "conference" &&
    key !== "division" &&
    key !== "decade" &&
    key !== "position"
  )
    return;
  return {
    key,
    title: key,
    caption: key[0].toUpperCase() + key.slice(1),
    name: (x) => sampleCategory(a, x, key),
    priority:
      key === "round" || key === "series"
        ? (x) => postseason(a, x, key)?.order ?? 0
        : key === "decade"
          ? (x) => parseInt(String(x.groups.decade), 10)
          : undefined,
  };
}
export function groupAxis(a: Facts) {
  return periodAxis(a) ?? splitAxes(a) ?? categoryAxis(a);
}

// A game can belong to one row per quarter. Keep those samples separate
// even when every team played every period. Never sum them as games.
function periodAxis(a: Facts): GroupAxis | undefined {
  const { period: p, by, subject, scope: q } = a;
  if (
    !p ||
    !q ||
    !("kind" in q) ||
    a.rank ||
    !by.includes(subject) ||
    new Set(by).size !== by.length ||
    q.compute?.length
  )
    return;
  const dims = by.filter((k) => k !== subject);
  const valid = periodsFor(p);
  if (valid) {
    if (dims.length !== 1 || dims[0] !== "period") return;
    const first = p === "quarters";
    return {
      key: first ? "quarter" : "half",
      caption: first ? "Quarter" : "Half",
      title: first ? "quarter" : "half",
      order: valid,
      name: (x: Sample) => {
        const value = x.groups.period;
        return typeof value === "string" && valid.includes(value)
          ? value
          : undefined;
      },
    };
  }
  const paired = dims.includes("outcome");
  if (!dims.includes("period_result") || dims.length !== (paired ? 2 : 1))
    return;
  const result = paired ? p + " and final result" : p + " result";
  return {
    key: "result",
    title: result,
    caption: paired ? p + " / Final" : result,
    name: (x: Sample) => {
      const { period_result: v, outcome } = x.groups;
      if (v !== "W" && v !== "L" && v !== "T") return;
      if (paired)
        return outcome === "W" || outcome === "L"
          ? p + " " + v + " · Final " + outcome
          : undefined;
      return p + " " + { W: "won", L: "lost", T: "tied" }[v];
    },
  };
}

export function samplesByAxis(a: Facts, axis: GroupAxis) {
  const points = [];
  for (const x of a.rows) {
    const label = axis.name(x);
    if (!label || !consistentPeriods(x, a.measures)) return;
    points.push({ x, label });
  }
  if (new Set(points.map((p) => p.label)).size !== points.length) return;
  const order = axis.order;
  const priority = axis.priority;
  if (priority) points.sort((x, y) => priority(x.x) - priority(y.x));
  if (order)
    points.sort((x, y) => order.indexOf(x.label) - order.indexOf(y.label));
  return { points, leaders: [] };
}

// A chronological or opponent breakdown can carry a short line just
// like a named subject. Fold W and L only for an exact final record.
// The chart, controls and files retain their individual source measures.
export function groupLine(a: Facts, datedRows = false) {
  const columns = a.measures;
  if (
    columns.length < 2 ||
    (!datedRows && (a.rank || !a.whole)) ||
    columns.some((c) => c.metric === "games")
  )
    return;
  const pair = recordPair(columns);
  const rate = pair && columns.find((c) => c.outcome === "win_pct");
  const recordFirst =
    pair && (!rate || columns.indexOf(pair.first) < columns.indexOf(rate));
  const combined = recordFirst ? pair?.first : rate;
  const records = new Map<Sample, string>();
  if (pair) {
    for (const x of a.rows) {
      const record = matchingRecord(x, pair, rate);
      if (!record) return;
      records.set(x, record.value);
    }
  }
  const merged = pair ? [pair.first, pair.other, rate] : [];
  const ordered = columns.filter((c) => c === combined || !merged.includes(c));
  // A compact three-stat line needs no extra row for shot counts,
  // record details or minute bases. Longer lines still preview two.
  const shortLine =
    ordered.length === 3 &&
    ordered.every(
      (c) =>
        c.basis === "average" &&
        !c.derived &&
        !c.perMinutes &&
        c.label.length <= 4 &&
        a.rows.every((x) => {
          const v = x.values[c.key];
          return (
            v && !v.uncertain && Number.isFinite(v.raw) && v.text.length <= 5
          );
        }),
    );
  const visible = shortLine ? ordered : ordered.slice(0, 2);
  if (
    visible.some(
      (c) =>
        (c.gameMark?.short ?? c.label).length > 12 ||
        ![
          "average",
          "fraction",
          "count",
          "total",
          "median",
          "deviation",
        ].includes(c.basis) ||
        a.rows.some((x) => {
          const v = x.values[c.key];
          return (
            !v || v.uncertain || !Number.isFinite(v.raw) || v.text.length > 9
          );
        }),
    )
  )
    return;
  // Short headings fit side by side. State the game basis once for
  // complementary extrema, preserving the requested measure order.
  const [first, second] = visible.map((c) => c.gameMark);
  const title =
    first && second && first.stat === second.stat && first.kind !== second.kind
      ? "Single-game " +
        first.kind +
        "s and " +
        second.kind +
        "s · " +
        first.stat
      : visible.some((c) => c.gameMark)
        ? new Intl.ListFormat("en").format(visible.map((c) => c.label))
        : undefined;
  return {
    title,
    columns: visible.map((c) => ({
      key: c.key,
      label:
        c === pair?.first
          ? outcomeLabel("record", a.period)!
          : (c.gameMark?.short ?? c.label),
      read: (x: Sample) => ({
        value: c === pair?.first ? records.get(x)! : x.values[c.key].text,
        detail:
          c === combined && rate
            ? recordFirst
              ? x.values[rate.key].text
              : records.get(x)
            : attemptsLabel(x, c),
      }),
    })),
    extras: columns
      .filter(
        (c) =>
          !visible.includes(c) &&
          !(combined && visible.includes(combined) && merged.includes(c)),
      )
      .map((c) => c.label),
  };
}

export function periodMetric(a: Facts, index: number) {
  const c = a.measures[index];
  return c.basis === "average" && !c.derived && !c.perMinutes
    ? matchupStat(c.metric)
    : c.label;
}

// A four-row card can hide an entire side of a teammate split. Prefer
// matched examples from this page, without changing the table, chart or
// original drill positions. A missing counterpart isn't a zero.
export function splitPreview(a: Facts, points: { x: Sample; label: string }[]) {
  if (points.length <= 4) return;
  const groups = new Map<string, typeof points>();
  for (const p of points) {
    const key = JSON.stringify(a.by.map((k) => p.x.groups[k]));
    const group = groups.get(key) ?? [];
    group.push(p);
    groups.set(key, group);
  }
  const pairs = [...groups.values()].filter(
    ([p, q, ...rest]) =>
      q && !rest.length && p.x.groups.presence !== q.x.groups.presence,
  );
  if (pairs.length) return { points: pairs.slice(0, 2).flat(), paired: true };
  const first = points[0].x.groups.presence;
  const second = points.find((p) => p.x.groups.presence !== first);
  if (second && !points.slice(0, 4).includes(second))
    return { points: [...points.slice(0, 3), second], paired: false };
}

// In an open field the same club or player can occur on both sides of an
// axis. Keep the subject and all its categories together, including in
// charts, downloads and the evidence for an individual row.
export function listedSplits(a: Facts) {
  const { scope: q, subject, rows } = a;
  if (
    !q ||
    a.by.length < 2 ||
    (a.purpose !== "breakdown" && a.purpose !== "ranking") ||
    !a.by.includes(subject) ||
    new Set(a.by).size !== a.by.length
  )
    return;
  const selected = a.ids;
  if (
    selected.length === 1 ||
    new Set(selected).size !== selected.length ||
    (selected.length && rows.some((x) => !x.id || !selected.includes(x.id))) ||
    ("calculation" in q && (q.split_difference || q.sequence || q.matchup))
  )
    return;
  const other = a.by.find((k) => k !== subject);
  const key =
    a.by.length === 2 && other && groupedCategory(other) ? other : undefined;
  const axis = groupAxis(a) ?? splitAxes(a, true);
  const presence = "calculation" in q && q.split_by_player;
  if ((!axis && !key) || (presence && !axis?.peer)) return;
  const category = axis?.title ?? key!;
  const label = (x: Sample) =>
    axis ? axis.name(x) : sampleCategory(a, x, key!);
  const parts = new Map<number, string>(),
    names = new Map<number, string>(),
    keys = new Set<string>();
  for (const x of rows) {
    const part = label(x);
    const key = JSON.stringify([x.id, part]);
    if (
      x.groups[subject] !== x.id ||
      Object.keys(x.groups).length !== a.by.length + (presence ? 1 : 0)
    )
      return;
    if (!part || typeof part !== "string" || keys.has(key)) return;
    keys.add(key);
    parts.set(x.drill, part);
    names.set(x.drill, x.name + " · " + part);
  }
  const guide = axis?.order
    ? "Games count separately in each " + category + " played."
    : (axis?.categories?.length ?? 0) > 1
      ? "Each row uses the conditions shown together."
      : a.by.includes("venue")
        ? "Home and road refer to the " + subject + " listed on each row."
        : a.by.includes("role")
          ? "Starts and bench appearances are shown separately for each player."
          : a.by.includes("outcome")
            ? "Wins and losses are shown separately for each " + subject + "."
            : "Each " + category + " is shown separately.";
  return {
    category,
    peer: axis?.peer,
    parts,
    names,
    guide,
    by: new Intl.ListFormat("en").format([
      subject,
      ...(axis?.categories ?? [category]),
    ]),
    caption: (subject === "team" ? "Team" : "Player") + " · " + category,
  };
}
