import { fullScore } from "../../lib/scoreField";
import { matchupStat } from "../../lib/search";
import { sideOrder } from "../../lib/splitDifference";
import { finalCount } from "./outcome";
import { postseason } from "./postseason";
import type { percentileReadings } from "./peerField";
import { targetLabels } from "./targetCount";
import { listedSplits } from "./groupAxes";
import { sampleAxis } from "./sampleAxis";

import { competition, type Position } from "./rankIntent";
import { ratingScope } from "./ratingTerms";
import { tagged } from "../../api/notes";
import { shownCutoff } from "./rankPopulation";
import { coveredOrderNote, cutoffTies } from "./answerNotes";
import { attemptsLabel } from "./linePhrase";
import { clubName, sampleParts } from "./gameScope";
import { scopeParts } from "./answerScope";
import { sampleCount } from "./split";
import { amount, plural } from "../../lib/resultDisplay";
import { groupSeason } from "../../lib/displayDates";
import { timeLabel } from "../../lib/groupDisplay";
import type { Facts, Sample } from "./answer";

// A single subject can have multiple ranked entries, including ties.
// Identify the complete observation before attaching any score. A
// winning percentage tie in particular need not mean identical W–L.
export function rankedParts(a: Facts) {
  const { rankingBy: rank, rows, scope: q, source: r } = a;
  if (
    !q ||
    !rank ||
    rank.within.length ||
    a.ids.length === 1 ||
    // Identify a verified row separately from proving the order of
    // the field. Open rankings still have to pass verifiedOrder.
    !a.validRows ||
    (!r.complete && (a.purpose !== "ranking" || a.ids.length)) ||
    (r.complete && !a.verifiedRows) ||
    (a.period &&
      (!("kind" in q) || a.period === "quarters" || a.period === "halves")) ||
    ("kind" in q &&
      (q.subtotals?.length ||
        q.grid ||
        q.boundary ||
        q.member ||
        q.opposed ||
        q.shots)) ||
    ("calculation" in q &&
      (q.split_by_player || q.matchup || q.sequence || q.court_minutes))
  )
    return;
  const samples = a.purpose === "linked" ? sampleAxis(a) : undefined;
  const splits =
    !samples && a.purpose === "ranking" ? listedSplits(a) : undefined;
  if (!samples && !splits) return;
  const rolling = samples?.frame.clock?.mode === "rolling";
  const category = samples?.title ?? splits!.category;
  const labels = new Map<Sample, string>();
  for (const x of rows) {
    const name = samples ? samples.name(x) : splits?.parts.get(x.drill);
    if (
      !name ||
      !x.certain ||
      !x.games ||
      !x.name ||
      !x.dates ||
      x.groups[a.subject] !== x.id
    )
      return;
    labels.set(x, category === "opponent" ? "vs " + name : name);
  }
  const metric = rank.measure;
  const measure =
    a.period &&
    metric.basis === "average" &&
    !metric.perMinutes &&
    !metric.derived
      ? [
          rank.order === "desc" ? "Highest" : "Lowest",
          !a.by.includes("period_result") && a.period,
          metric.metric === "pts"
            ? "scoring average"
            : "average " + matchupStat(metric.metric),
        ]
          .filter(Boolean)
          .join(" ")
      : rank.title;
  const heading = measure + " by " + category;
  const units =
    samples?.frame.clock && (samples.frame.labels?.length ?? 0) < 2
      ? rolling
        ? "stretch"
        : "end date"
      : category === "opponent"
        ? "matchup"
        : "split";
  return {
    ...groupCredits(a, category, labels),
    heading,
    unit: units,
    cue: "Select a result for games",
    rolling,
    clock: samples?.frame.clock,
    subject:
      splits?.caption ??
      (a.subject === "team" ? "Team" : "Player") + " · " + samples!.caption,
    guide:
      [
        rolling && samples?.frame.denominator,
        samples?.frame.explanation ??
          (rolling ? "Overlapping stretches allowed" : undefined),
      ]
        .filter(Boolean)
        .join(" · ") || undefined,
    column: category,
  } as const;
}
// Rank player or team seasons (or months), not career totals. The same
// player can legitimately hold several places, even in a two-person field.
export function rankedIntervals(a: Facts) {
  const { subject, by, rows } = a;
  const personal = a.rankingBy?.within[0] === subject;
  if (
    !a.scope ||
    by.length !== 2 ||
    !by.includes(subject) ||
    (a.ids.length === 1 && !personal)
  )
    return;
  const key = by.find((k) => k !== subject);
  if (key !== "season" && key !== "month") return;
  const bounded = !personal && provisionalCalendar(a);
  // Some studies settle the positions and ties before the wider field.
  // This authorizes a labelled preview only, never a trend or extra drill.
  const confirmed =
    a.source.complete === false &&
    "view" in a.source &&
    a.source.drill == null &&
    !a.source.support &&
    a.rankingBy?.within.length === 1 &&
    a.rows.every(
      (x) =>
        "keys" in x.row &&
        !x.row.missing?.length &&
        !Object.keys(x.row.evidence?.value_ranges ?? {}).length,
    )
      ? shownCutoff(a)
      : undefined;
  const labels = new Map<Sample, string>();
  for (const x of rows) {
    const value = x.groups[key];
    const span = bounded ? periodEnvelope(x) : x.dates;
    if (
      (!bounded && (!x.certain || !x.games)) ||
      !span ||
      x.groups[subject] !== x.id ||
      typeof value !== "string" ||
      (key === "season"
        ? groupSeason(a.scope, value, ...span) !== value
        : !/^\d{4}-(0[1-9]|1[0-2])$/.test(value) ||
          !span.every((d) => d.startsWith(value + "-"))) ||
      ("sample" in x.row && x.games !== x.row.sample.games)
    )
      return;
    labels.set(x, timeLabel(key, value));
  }
  return section(a, key, labels, !!bounded, confirmed, personal);
}
export function section<K extends string>(
  a: Facts,
  key: K,
  labels: Map<Sample, string>,
  bounded: boolean,
  confirmed: ReturnType<typeof shownCutoff>,
  personal: boolean,
) {
  const { subject } = a;
  return {
    key,
    bounded,
    confirmed,
    personal,
    partition: personal ? subject : key,
    ...groupCredits(a, key, labels),
  } as const;
}
export function groupCredits<K extends string>(
  a: Facts,
  key: K,
  labels: Map<Sample, string>,
) {
  const { subject } = a;
  const human = axisName(a, key);
  const group =
    (subject === "player" ? "Player" : "Team") +
    " · " +
    human[0].toUpperCase() +
    human.slice(1);
  function get(x: Sample) {
    const when = labels.get(x)!;
    return {
      kind: "interval" as const,
      name: x.name,
      when,
      label: x.name + " · " + when,
      cell: x.name + "\n" + when,
    };
  }
  return {
    cue: a.report
      ? ""
      : "Select a " +
        (key === "month" || key === "season" ? key : subject) +
        " for games",
    dimension: key,
    unit: `${subject} ${key}`,
    subject: group,
    titles: new Map(a.measures.map((c) => [c.key, c.label])),
    get,
    identify: (row: Sample["row"]) => {
      const x = a.locate(row);
      return x && labels.has(x) ? get(x) : undefined;
    },
  } as const;
}

export function partitionedOrder(
  a: Facts,
  interval: ReturnType<typeof section>,
  active: Position[],
) {
  const rank = a.rankingBy!,
    c = rank.measure,
    r = a.source;
  const partitions = new Map<string, Position[]>();
  for (const entry of active) {
    const { x } = entry;
    const v = x.values[rank.key];
    if (
      !interval.bounded &&
      (v.uncertain ||
        v.raw == null ||
        !Number.isFinite(v.raw) ||
        x.row.rank! + x.row.tied! - 1 > r.group_count ||
        (rank.cutoff && x.row.rank! > rank.cutoff) ||
        (c.metric === "games" && x.games !== v.raw))
    )
      return;
    const key = JSON.stringify(rank.within.map((k) => x.groups[k]));
    const field = partitions.get(key) ?? [];
    field.push(entry);
    partitions.set(key, field);
  }
  // Ordering by period is for the overview only. Keep the raw row,
  // placement and drill identifier together for sorting and exports.
  const keys = [...partitions.keys()];
  const fields = keys.map((k) => partitions.get(k)!);
  if (!fields.length) return;
  const firsts: Sample[][] = [];
  let preview;
  for (const [i, field] of fields.entries()) {
    if (interval.bounded) {
      const remaining =
        i === fields.length - 1 ? r.group_count - r.rows.length : 0;
      const result = periodFirsts(
        field.map((p) => p.x),
        remaining,
      );
      if (!result) return;
      if (Array.isArray(result)) firsts.push(result);
      else preview = result;
    } else {
      if (!competition(field, rank, r.has_more && i === fields.length - 1))
        return;
      firsts.push(field.filter((p) => p.position === 1).map((p) => p.x));
    }
  }
  // Verify a page edge in source order first. Only the confirmed groups
  // can be put into the basketball calendar for the summary.
  if (!interval.personal && !preview) {
    const by = (x: Sample, y: Sample) => {
      for (const k of rank.within) {
        const l = String(x.groups[k]),
          r = String(y.groups[k]);
        if (l === r) continue;
        const sides = sideOrder(k);
        if (sides) return sides.indexOf(l) - sides.indexOf(r);
        if (k === "round" || k === "series") {
          const diff = postseason(a, x, k)!.order - postseason(a, y, k)!.order;
          if (diff) return diff;
        }
        return l.localeCompare(r);
      }
      return 0;
    };
    fields.sort((x, y) => by(x[0].x, y[0].x));
    firsts.sort((x, y) => by(x[0], y[0]));
  }
  const ordered = fields.flat().map((p) => p.x);
  return { firsts, preview, ordered };
}
export function axisName(a: Facts, key: string) {
  if (key === "period") return a.period === "quarters" ? "quarter" : "half";
  if (key === "outcome") return a.period ? "final result" : "result";
  if (key === "period_result") return a.period + " result";
  return key;
}

// Rank independently inside each period. No global winner, difference,
// runner-up or combined qualification count exists in this answer.
export function separateLeaders(
  a: Facts,
  {
    entry,
    firsts,
    preview,
  }: {
    entry: ReturnType<typeof section>;
    firsts: Sample[][];
    preview?: TiePreview;
  },
  sorted: Sample[],
  {
    warning,
    notices,
    volume,
    percentiles,
    selected,
    unit,
  }: {
    warning: string;
    notices: string[];
    volume: (x: Sample) => string;
    percentiles?: ReturnType<typeof percentileReadings>;
    selected?: string;
    unit: string;
  },
) {
  const { key } = entry,
    c = a.measures[0];
  const count = c.metric === "games";
  const { title, limit, short } = intervalTitle(
    a,
    key,
    c.rating ? c.label.toLowerCase() : unit,
  );
  const personal = entry.personal;
  const dimension = axisName(a, key);
  const per = entry.personal ? entry.partition : dimension;
  const heading = personal
    ? key === "season" || key === "month"
      ? title + " in a " + key + " · By " + per
      : title +
        (key === "opponent" ? " against one opponent" : " by " + dimension) +
        " · Per " +
        per
    : "By " + dimension + " · " + title;
  // The preview exclusively contains exact credits. Retain the complete
  // source warning with the data and on the table where marks can occur.
  if (entry.confirmed)
    notices = notices.filter((n) => !tagged(a.source, n, "marked_values"));
  if (entry.bounded) {
    const excluded = a.coverage.excluded!;
    warning = [
      warning,
      a.coverage.possible?.length &&
        "Possible additions include " +
          new Intl.ListFormat("en").format(a.coverage.possible),
      plural(excluded, "unresolved " + a.subject + "-game record") +
        " excluded",
    ]
      .filter(Boolean)
      .join(" · ");
    notices = notices.filter(
      (n) =>
        !coveredOrderNote(a.source, n, excluded, a.coverage.additional) &&
        !tagged(a.source, n, "verified_values", "marked_values"),
    );
  }
  // The first page can terminate before even the first tie is complete.
  // Describe the common verified count, never promote a visible name.
  const prefix = !firsts.length && preview;
  if (percentiles)
    notices = notices.filter((n) => !tagged(a.source, n, "percentile"));
  // A shared header belongs only to a proved sweep of the complete
  // result. A truncated list, a tie or a change of club keeps row art.
  const leaders = firsts.map((f) => f[0]);
  const one = leaders[0];
  const actor =
    !personal &&
    !entry.bounded &&
    !preview &&
    a.whole &&
    leaders.length > 1 &&
    one.id &&
    leaders.every(
      (x) =>
        x.row.tied === 1 &&
        x.id === one.id &&
        x.name === one.name &&
        x.art.teamId === one.art.teamId &&
        x.art.season === one.art.season &&
        x.art.team === one.art.team,
    )
      ? one
      : undefined;
  const compact = !preview && firsts.flat().length <= 6;
  const shown = prefix
    ? [[prefix.x]]
    : compact
      ? firsts
      : firsts.slice(0, key === "period" ? 4 : 3);
  const describe = (x: Sample) =>
    (personal && key === "opponent" ? "vs " : "") + entry.get(x).when;
  const entries = shown.map((peers) => {
    const x = peers[0],
      when = describe(x),
      n = x.row.tied!;
    const range = x.values[c.key].range;
    if (prefix)
      return {
        x,
        group: when,
        value: x.values[c.key].text,
        unit: x.games === 1 ? "game" : "games",
        basis:
          prefix.tied +
          " tied on verified games" +
          (prefix.provisional ? " · Tie may change" : ""),
      };
    if (personal && n > 1) {
      const periods = peers.map((v) => {
        const label = describe(v);
        const attempts = attemptsLabel(v, c) || volume(v);
        const detail = [!count && plural(v.games!, "game"), attempts]
          .filter(Boolean)
          .join(" · ");
        return label + (detail ? " (" + detail + ")" : "");
      });
      return {
        x,
        value: x.values[c.key].text,
        unit: count ? (x.games === 1 ? "game" : "games") : unit,
        basis:
          peers.length === n && n <= 3
            ? new Intl.ListFormat("en").format(periods) + " tied"
            : plural(n, dimension) + " tied for first · See table",
      };
    }
    if (entry.bounded && !x.row.evidence?.ties_complete) {
      return {
        x,
        group: peers.length > 1 ? when : undefined,
        value: range ? range.join("–") : x.values[c.key].text,
        unit: !range && x.games === 1 ? "game" : "games",
        basis:
          peers.length > 1
            ? "At least " + peers.length + " tied for first"
            : when + " · First, possibly tied",
      };
    }
    const joint = n > 1;
    const group = joint
      ? (compact || n <= 3) && peers.length === n
        ? when + " · " + n + " tied"
        : when
      : undefined;
    const names =
      joint && peers.length === n && (compact || n <= 3)
        ? new Intl.ListFormat("en").format(
            peers.map((p) => {
              const attempts = attemptsLabel(p, c) || volume(p);
              return !attempts
                ? p.name +
                    (key === "period"
                      ? " (" + plural(p.games!, "game") + ")"
                      : "")
                : p.name +
                    " (" +
                    plural(p.games!, "game") +
                    " · " +
                    attempts +
                    ")";
            }),
          )
        : undefined;
    const shot = attemptsLabel(x, c);
    return {
      x,
      group: actor ? when : group,
      value: c.targets
        ? x.values[c.key].text + " of " + c.targets.length
        : x.values[c.key].text,
      unit: c.targets
        ? ""
        : count
          ? x.games === 1
            ? "game"
            : "games"
          : shot || c.basis === "fraction"
            ? ""
            : unit,
      basis: [
        joint
          ? (names ?? plural(n, a.subject) + " tied for first")
          : [
              !actor && when,
              !personal && a.rankingBy?.cutoff !== 1 && "#1",
              !count && sampleCount(x.games!, "games"),
              shot ?? volume(x),
            ]
              .filter(Boolean)
              .join(" · "),
        percentiles?.label(x),
      ]
        .filter(Boolean)
        .join(" · "),
    };
  });
  const allNamed =
    personal &&
    a.ids.length === shown.length &&
    a.ids.every((id) => shown.some((peers) => peers[0].id === id));
  if (
    a.whole &&
    !preview &&
    firsts.length === shown.length &&
    a.rankingBy?.cutoff === 1 &&
    firsts.every((peers) => peers[0].row.tied === peers.length)
  ) {
    notices = notices.filter((n) => !cutoffTies(n, a.source));
  }
  const scope = [
    ...scopeParts(
      a,
      key === "period" ? "perPeriod" : short ? "briefRank" : "all",
    ),
    targetLabels(a, c),
    c.rating && ratingScope(a),
    percentiles?.context,
    !allNamed && selected,
    personal && a.rankingBy?.cutoff === 1 && key !== "season" && key !== "month"
      ? "Ties included"
      : limit,
  ]
    .filter(Boolean)
    .join(" · ");
  const more =
    a.source.has_more || a.source.offset
      ? "More results available"
      : firsts.length > shown.length
        ? "Showing " +
          shown.length +
          " of " +
          plural(
            firsts.length,
            a.rankingBy!.within.length > 1 ? "combination" : per,
          )
        : "";
  // These totals count appearances, not players, rank positions or
  // unique NBA games. Only use the same selection before the rank cap.
  const source = a.source;
  const qualified =
    !("view" in source) &&
    source.drill == null &&
    !a.period &&
    !source.request.sequence &&
    (!source.request.basis || source.request.basis === "game") &&
    (a.complete || a.confirmed) &&
    source.qualified?.performances;
  const matched = !("view" in source) && source.matched?.performances;
  const participation =
    qualified &&
    matched &&
    Number.isSafeInteger(matched) &&
    Number.isSafeInteger(qualified) &&
    qualified > 0 &&
    qualified < matched
      ? amount(qualified) +
        " of " +
        amount(matched) +
        (a.coverage.excluded ? " verified" : "") +
        (a.subject === "player" ? " player appearances" : " team games") +
        " counted after qualification"
      : "";
  const context = [scope, more].filter(Boolean).join(" · ");
  // The grouping period selects appearances even if the value is for
  // the full game. A credit alone can establish participation.
  const condition =
    key === "period" &&
    a.subject === "player" &&
    (fullScore(c.metric) ||
      a.source.notes.some((n) => tagged(a.source, n, "period_activity")))
      ? "Only games with playing time or a credited play in that " + dimension
      : undefined;
  const limited =
    key === "period" && c.basis === "average" && !prefix
      ? shown
          .filter((peers) => peers.some((x) => x.games === 1))
          .map((peers) => entry.get(peers[0]).when)
      : [];
  const story = limited.length
    ? "In " +
      new Intl.ListFormat("en").format(limited) +
      ", one game was enough to lead or share the lead."
    : actor && ["period", "month", "season", "round", "series"].includes(key)
      ? (a.subject === "team"
          ? clubName(actor.name).replace(/^the /, "The ")
          : actor.name) +
        " ranked first in " +
        (leaders.length === 2
          ? "each " + dimension
          : "all " + plural(leaders.length, dimension)) +
        " shown in the table."
      : !personal &&
          !entry.bounded &&
          ["month", "season", "period", "round"].includes(key) &&
          a.whole &&
          leaders.length >= 2 &&
          leaders.every((x) => x.row.tied === 1) &&
          new Set(leaders.map((x) => x.id)).size === leaders.length
        ? "A different " +
          a.subject +
          " ranked first in each of the " +
          plural(leaders.length, dimension) +
          " listed."
        : undefined;
  const chart =
    !entry.bounded &&
    !entry.confirmed &&
    a.whole &&
    sorted.length > 1 &&
    sorted.length <= 16
      ? sorted.map((x) => ({
          x,
          label: [
            personal ? x.name : entry.get(x).when,
            (x.row.tied! > 1 ? "T" : "#") +
              x.row.rank +
              " " +
              (personal ? describe(x) : x.name),
          ].join(" · "),
        }))
      : undefined;
  return {
    entry,
    actor,
    heading,
    entries,
    chart,
    tag: heading,
    story,
    warning,
    notices,
    context,
    standalone: [
      actor?.name,
      heading,
      condition,
      scope,
      allNamed && selected,
      warning,
    ]
      .filter(Boolean)
      .join(" · "),
    unit,
    participation,
    classicContext: context,
    condition,
    partial: undefined,
    tied: undefined,
    credits: "",
    game: false,
    runner: undefined,
    date: undefined,
  };
}

export function intervalTitle(a: Facts, key: string, unit: string) {
  const rank = a.rankingBy!,
    c = rank.measure;
  const count = c.metric === "games";
  const basis =
    count &&
    !a.period &&
    a.steps.every((s) => "stat" in s || "venue" in s || "wl" in s)
      ? sampleParts(
          a.steps,
          { identities: a.identities },
          a.period,
          a.subject === "team",
        )
      : undefined;
  const label = basis
    ? [basis.noun, basis.suffix].filter(Boolean).join(" ")
    : count
      ? "games"
      : c.targets
        ? "targets met"
        : finalCount(c)
          ? unit.toLowerCase()
          : unit;
  const direction =
    count || finalCount(c) || c.targets || c.basis === "total"
      ? rank.order === "desc"
        ? "Most"
        : "Fewest"
      : rank.direction;
  const title =
    direction +
    " " +
    (c.basis === "total" ? label.replace(/^Total /, "") : label);
  const per =
    rank.within[0] === a.subject
      ? a.subject
      : key === "period"
        ? a.period === "quarters"
          ? "quarter"
          : "half"
        : axisName(a, key);
  const limit = !rank.limit
    ? ""
    : per === a.subject && rank.includeTies && rank.cutoff
      ? (rank.cutoff === 1
          ? "Top " + axisName(a, key)
          : "Top " + plural(rank.cutoff, axisName(a, key))) +
        " per " +
        per +
        ", including ties"
      : rank.cutoff === 1 && rank.includeTies
        ? key === "team"
          ? "First on each team, including ties"
          : "First in each " + per + ", including ties"
        : rank.includeTies &&
            rank.cutoff &&
            (key === "team" ||
              key === "period" ||
              key === "round" ||
              rank.within.length > 1)
          ? "Top " + rank.cutoff + " per " + per + ", including ties"
          : rank.limit + " per " + per;
  return { title, limit, short: !!basis };
}

// A period can have a certain first place while the number of games or
// identity of its co-leaders is unsettled. Check each tie set separately
// below. A page never certifies a population, comparison or drill.
function provisionalCalendar(a: Facts) {
  const { source: r, rankingBy: rank, coverage } = a;
  return (
    r.complete === false &&
    r.rank_complete === false &&
    (a.whole ||
      (r.has_more &&
        !r.offset &&
        r.drill == null &&
        r.group_count > r.rows.length &&
        r.rows.length === r.page_size &&
        ("view" in r ? !r.order_by : !r.display_order))) &&
    !!a.generation &&
    !!coverage.excluded &&
    Number.isSafeInteger(coverage.excluded) &&
    coverage.excluded > 0 &&
    coverage.additional === (coverage.possible?.length ?? 0) &&
    !coverage.possible?.some((v) => !v.trim()) &&
    new Set(coverage.possible).size === coverage.additional &&
    rank?.measure.metric === "games" &&
    rank.key === "games" &&
    rank.within.length === 1 &&
    rank.cutoff === 1 &&
    rank.includeTies &&
    ("view" in r
      ? !r.withheld?.length &&
        r.stages.length === 1 &&
        r.stages[0].name === r.view &&
        !r.stages[0].complete &&
        r.stages[0].groups === r.group_count &&
        r.stages[0].additional_possible_groups === coverage.additional &&
        !r.stages[0].excluded.withheld_subjects
      : !r.context_only)
  );
}

// Some formats suppress an uncertain first/last game. Validate the
// entire supplied date range against the group, never choose a date.
function periodEnvelope(x: Sample): Sample["dates"] {
  if ("sample" in x.row) return x.dates;
  const { values, evidence: e } = x.row;
  if (!e) return;
  const dates = ["first_date", "last_date"].map((k) => {
    const range = e.value_ranges[k];
    if (!e.uncertain_measures.includes(k))
      return range ? undefined : [values[k], values[k]];
    if (
      range?.length === 2 &&
      typeof range[0] === "string" &&
      typeof range[1] === "string" &&
      range[0] <= range[1] &&
      values[k] == null
    )
      return range;
  });
  const start = dates[0]?.[0],
    end = dates[1]?.[1];
  if (
    typeof start === "string" &&
    typeof end === "string" &&
    start <= end &&
    dates.every((span) =>
      span?.every((d) => typeof d === "string" && start <= d && d <= end),
    )
  )
    return [start, end];
}

type TiePreview = { x: Sample; tied: number; provisional: boolean };
export function periodFirsts(
  group: Sample[],
  remaining: number,
): Sample[] | TiePreview | undefined {
  const n = group[0].row.evidence?.verified_tied;
  if (
    !n ||
    !Number.isSafeInteger(n) ||
    n < group.length ||
    n > group.length + remaining
  )
    return;
  const first: Sample[] = [];
  let lower = 1,
    upper = Infinity;
  for (const x of group) {
    const {
        row,
        values: { games: v },
      } = x,
      e = row.evidence;
    if (
      !e?.eligibility_complete ||
      e.verified_rank !== 1 ||
      e.verified_tied !== n ||
      e.position_complete == null ||
      e.ties_complete == null ||
      e.membership_complete !== e.position_complete ||
      !e.uncertain_measures.every((k) =>
        ["games", "first_date", "last_date"].includes(k),
      ) ||
      (row.rank != null && (!e.position_complete || row.rank !== 1)) ||
      (row.tied != null && (!e.ties_complete || row.tied !== n)) ||
      ("outcomes" in e && e.outcomes?.length) ||
      row.missing?.length ||
      (e.rank_range &&
        (e.position_complete ||
          e.rank_range.length !== 2 ||
          e.rank_range[0] !== 1 ||
          !Number.isSafeInteger(e.rank_range[1]) ||
          e.rank_range[1] < 2))
    )
      return;
    if (e.position_complete) first.push(x);
    // Counts need to be compatible with a tie on the verified games.
    // A bound is not the count used to rank the row.
    const range = v.range;
    if (
      v.missing ||
      v.uncertain !== !!range ||
      (range &&
        (range.length !== 2 ||
          !range.every(Number.isSafeInteger) ||
          range[0] < 1 ||
          range[1] <= range[0])) ||
      (v.raw == null
        ? !range || "sample" in row
        : !Number.isSafeInteger(v.raw) ||
          v.raw !== x.games ||
          (range && (v.raw < range[0] || v.raw > range[1])))
    )
      return;
    lower = Math.max(lower, v.raw ?? range![0]);
    upper = Math.min(upper, v.raw ?? range![1]);
  }
  if (lower > upper) return;
  if (n > group.length) {
    const x = group.find((x) => !x.values.games.uncertain);
    if (
      !x ||
      group.some(
        (t) => t.row.evidence!.ties_complete !== x.row.evidence!.ties_complete,
      )
    )
      return;
    return { x, tied: n, provisional: !x.row.evidence!.ties_complete };
  }
  if (!first.length) return;
  if (
    group.every(
      (x) =>
        x.certain &&
        x.row.rank === 1 &&
        x.row.tied === group.length &&
        x.row.evidence?.ties_complete,
    )
  )
    return group;
  // A certain subset can name every assured co-leader with a lower
  // bound on the tie size. Never attribute one person's range to a group.
  if (
    group.every((x) => !x.row.evidence?.ties_complete) &&
    (first.length === 1 ||
      first.every((x) => x.certain && x.games === first[0].games))
  )
    return first;
}

export function rankedSplitStory(
  a: Facts,
  leaders: Sample[],
  tied: number,
  parts: NonNullable<ReturnType<typeof rankedParts>>,
) {
  const [first] = leaders;
  const rank = a.rankingBy!;
  if (!first || leaders.length !== tied) return;
  if (parts.rolling && tied > 1 && leaders.every((x) => x.id === first.id)) {
    return (
      first.name +
      " held " +
      (tied === 2 ? "both" : "all " + tied) +
      " of the top spots."
    );
  }
  if (rank.winning && tied > 1 && leaders.every((x) => x.record)) {
    const order = [...leaders].sort((p, q) => p.games! - q.games!);
    if (order[0].games !== order.at(-1)!.games) {
      return (
        "The " +
        plural(tied, parts.unit) +
        " tied at " +
        first.record!.percent +
        ", with records from " +
        order[0].record!.value +
        " to " +
        order.at(-1)!.record!.value +
        "."
      );
    }
  }
  if (parts.column === "opponent" && tied === 1)
    return (
      first.name +
      " posted the " +
      rank.title[0].toLowerCase() +
      rank.title.slice(1) +
      " " +
      parts.get(first).when +
      "."
    );
}
