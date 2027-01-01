import { omittedSample } from "./answerSplit";
import { described } from "./answerMeasures";
import {
  sampleAxis,
  rankedAxis,
  runningPage,
  windowDescription,
} from "./sampleAxis";
import { ratingScope } from "./ratingTerms";
import { reportable } from "./seasonRating";
import { tagged, excludedNote } from "../../api/notes";
import { sharedArt } from "./artwork";
import { openField } from "../../lib/search";
import {
  cutoffGroup,
  consistentOpening,
  continuedFirst,
  rankedUnit,
} from "./rankIntent";
import { undefinedRate, cutoffTies, missingRest } from "./answerNotes";
import { determinedByResult, finalRecord } from "./outcome";
import { teamFieldLine } from "./teamField";
import { windowNote } from "./studyWindow";
import { minuteRate } from "../../lib/quantities";
import {
  type GroupAxis,
  listedSplits,
  splitPreview,
  samplesByAxis,
  periodMetric,
  groupLine,
} from "./groupAxes";
import { qualifiedBeforeLimit, type RankPopulation } from "./rankPopulation";
import {
  clubName,
  conditionPhrase,
  countedSample,
  sampleParts,
  searchedSeasons,
  shootingPhrase,
} from "./gameScope";
import { sampleCount, surname } from "./split";
import type { Facts, Sample } from "./answer";
import type { Stage, StudyResult } from "../../api/study";
import { metricLabels, type Metric } from "../../api/search";
import {
  calendarBounds,
  calendarGaps,
  chronology,
  missingPeriods,
  noGamesLabel,
  periodsInOrder,
  timeLabel,
} from "../../lib/groupDisplay";
import { appearanceGroups, plural } from "../../lib/resultDisplay";
import { teamSubject, studyTeam } from "../../lib/studyTeams";
import { dimensionLabel, confirmedFirst } from "./groupFinding";
import { gameMinimum, scopeParts } from "./answerScope";
import { groupSample, partitionOverview } from "./groupSample";
import { shot, sampleBasis, attemptsLabel, withShotBasis } from "./linePhrase";
import { dateSpan } from "../../lib/displayDates";

// These are evidence claims, independent of display order, page size
// and whether a numerical range can also be narrowed to a single value.
export function studyPositions(r: StudyResult, stage: Stage, a: Facts) {
  const rank = stage.rank;
  const meta = r.stages.find((s) => s.name === r.view);
  const unsettled =
    !r.membership_complete ||
    meta?.membership_complete === false ||
    !!r.possible_entrants?.length ||
    !!r.additional_possible_groups ||
    !!r.withheld?.length;
  const disputed =
    r.rank_complete === false ||
    meta?.rank_complete === false ||
    (!!rank &&
      r.rows.some(
        ({ evidence: e }) =>
          e?.position_complete === false || e?.ties_complete === false,
      ));
  const unsafe = !r.complete || unsettled || disputed;
  const status = unsettled
    ? "Qualifying groups may change"
    : disputed
      ? "Ranks or ties may change"
      : r.rank_complete
        ? "Ranks confirmed · Check marked values"
        : "Membership confirmed · Check marked values";
  const global =
    rank &&
    !rank.within?.length &&
    !rank.focus_id &&
    !r.offset &&
    !r.support &&
    r.drill == null;
  const valid = !rank || consistentOpening(a);
  const leaders = (valid ? (r.leaders ?? r.rows) : []).filter(
    (x) =>
      x.rank === 1 &&
      (unsafe
        ? global &&
          confirmedFirst(x.evidence) &&
          x.tied === x.evidence.verified_tied
        : x.evidence.position_complete === true &&
          x.evidence.ties_complete !== false),
  );
  const provisional =
    valid && unsafe && global && !leaders.length
      ? r.rows.find(
          ({ evidence: e }) =>
            e.verified_rank === 1 &&
            e.position_complete === false &&
            e.rank_range?.[0] === 1 &&
            e.eligibility_complete &&
            e.membership_complete,
        )
      : undefined;
  return {
    unsafe,
    leaders,
    provisional,
    status,
    // Only add a second warning if the first one concerns membership alone.
    warnPositions: !!rank && unsettled && (disputed || !r.rank_complete),
  };
}

// Preserve an exact relation to the drill even if a table is locally
// resorted. Use an alias only as a caption, never to group or compare.
export function opponent(a: Facts, x: Sample) {
  const id = x.groups.opponent;
  if (typeof id !== "number" || !a.scope) return;
  const known = studyTeam(id, a.scope);
  if ("keys" in x.row) return known ?? x.row.labels.opponent;
  if (!("view" in a.source)) return known ?? dimensionLabel(a.source, x.row);
}
type Dimension = "opponent" | "month" | "season";
export function validPage({ source: r, rows }: Facts) {
  const start = r.offset ?? 0;
  const end = start + rows.length;
  return (
    Number.isSafeInteger(start) &&
    start >= 0 &&
    Number.isSafeInteger(r.group_count) &&
    end <= r.group_count &&
    !!r.has_more === end < r.group_count
  );
}

function subjectField(a: Facts, partitioned = false) {
  const { source: r, scope: q } = a;
  return !!(
    q &&
    (partitioned ||
      openField(q) ||
      (a.subjects &&
        !a.whole &&
        a.ids.length === r.group_count &&
        new Set(a.ids).size === a.ids.length &&
        a.rows.every((x) => x.id != null && a.ids.includes(x.id)))) &&
    a.measures.length &&
    r.complete &&
    a.verifiedRows &&
    r.generation &&
    r.drill == null &&
    validPage(a) &&
    (!q.basis || q.basis === "game") &&
    (!("view" in r) || (!r.support && r.request.stages.length === 1)) &&
    !("kind" in q
      ? q.shots ||
        q.window ||
        (q.compute?.length && !a.measures.every(described)) ||
        q.opposed ||
        q.member ||
        q.boundary ||
        q.grid ||
        q.subtotals?.length ||
        q.bands?.length ||
        q.game_ids?.length
      : q.limit ||
        q.analysis?.within.length ||
        q.calculation === "games" ||
        q.court_minutes)
  );
}

// A verified page from an unranked list describes only the rows shown.
// It cannot support a leader, a gap or a claim about unseen performances.
export function unrankedListing(a: Facts) {
  const { source: r, rows, subject, measures } = a;
  const trials =
    a.reduction && "trialField" in a.reduction && a.reduction.trialField;
  const ratings = a.report;
  const years = ratings && !ratings.year;
  // A chronological summary is only meaningful within a single
  // identity. Never pool seasons, relabel a partial page, or infer a trend.
  const reports =
    years && "view" in r && r.stages.find((stage) => stage.name === r.view);
  const series =
    reports &&
    reports.complete &&
    reports.membership_complete &&
    reports.groups === rows.length &&
    !reports.additional_possible_groups &&
    a.whole &&
    rows.length > 1 &&
    rows.every((x) => x.id === rows[0].id)
      ? periodsInOrder("season", rows, (x) => x.groups.season)
      : undefined;
  const splits = years
    ? {
        parts: new Map(
          rows.map((x) => [x.drill, String(x.groups.season).replace("-", "–")]),
        ),
        names: new Map(
          rows.map((x) => [
            x.drill,
            x.name + " · " + String(x.groups.season).replace("-", "–"),
          ]),
        ),
        guide: "Each season is shown separately.",
        by: subject + " and season",
        category: "season",
        caption: cap(subject) + " · Season",
      }
    : listedSplits(a);
  if (
    (a.purpose !== "breakdown" && !a.subjects) ||
    !rows.length ||
    (ratings
      ? (a.subjects && a.whole) ||
        !reportable(a) ||
        !validPage(a) ||
        ratings.stage.rank ||
        ratings.stage.having?.length
      : trials
        ? !validPage(a)
        : !subjectField(a, !!splits)) ||
    (!splits && new Set(rows.map((x) => x.id)).size !== rows.length) ||
    rows.some(
      (x) =>
        !x.id ||
        x.groups[subject] !== x.id ||
        x.drill < 0 ||
        x.drill >= r.group_count ||
        !Number.isSafeInteger(x.drill) ||
        (!ratings && !trials && !x.dates) ||
        x.row.rank != null ||
        ("keys" in x.row && (!x.row.labels[subject] || x.row.context.empty)) ||
        measures.some((m) => {
          const v = x.values[m.key];
          return (
            !v ||
            (v.uncertain && !v.noAttempts && !trials) ||
            (m.metric === "games" && x.games !== v.raw)
          );
        }),
    )
  )
    return;
  const includes = rows.map((x) => withShotBasis(x, measures));
  const featured = measures.filter((m, i) => {
    if (i && determinedByResult(a, m)) return false;
    if (
      !m.derived &&
      measures
        .slice(0, i)
        .some(
          (c) =>
            c.equivalent === m.key &&
            rows.every(
              (x) =>
                Math.abs(x.values[c.key].raw! - x.values[m.key].raw!) < 1e-12,
            ),
        )
    )
      return false;
    return includes.some((columns) => columns.includes(m));
  });
  const heading = trials
    ? (featured[0].basis === "fraction"
        ? "Share of games with "
        : "Games with ") + featured[0].label
    : featured.map((m) => m.label).join(", ") +
      " by " +
      (splits?.by ?? subject);
  const scope = scopeParts(a);
  if (ratings) scope.push(ratingScope(a));
  const chronological = series?.map((p) => p.row);
  if (series && ratings && splits) {
    const c = featured[0],
      first = series[0],
      last = series.at(-1)!;
    const owner =
      subject === "player" ? first.row.name + "’s on-court " : "The ";
    splits.guide =
      owner +
      c.label.toLowerCase() +
      " was " +
      first.row.values[c.key].text +
      " in " +
      first.label +
      " and " +
      last.row.values[c.key].text +
      " in " +
      last.label +
      ".";
    const missing = missingPeriods(
      "season",
      series,
      undefined,
      "",
      ratings.stage,
    ).detail;
    if (missing) scope.push(missing);
  }
  if (splits && "peer" in splits && splits.peer) {
    const peer = splits.peer;
    scope.push("With and without " + peer);
    if (a.whole && a.ids.length <= 4 && a.ids.length >= 2) {
      for (const id of a.ids) {
        const items = rows.filter((x) => x.id === id);
        if (
          items.length &&
          new Set(items.map((x) => x.groups.presence)).size === 1
        ) {
          scope.push(
            items[0].name +
              " had no qualifying games " +
              (items[0].groups.presence === "without" ? "with " : "without ") +
              peer,
          );
        }
      }
    }
  }
  const league =
    a.scope &&
    openField(a.scope) &&
    !a.scope.team_ids?.length &&
    !a.scope.player_ids?.length &&
    !a.scope.opponent_ids?.length &&
    a.complete &&
    r.membership_complete !== false;
  const averageTest = a.having.some((t) =>
    measures.some((m) => m.basis === "average" && m.key === t.column),
  );
  const sole =
    !splits && r.group_count === 1
      ? "Only one " +
        subject +
        " qualified" +
        (league ? " leaguewide" : "") +
        (averageTest && !gameMinimum(a) ? ". No minimum games set" : "")
      : undefined;
  const line = (n: number) =>
    series
      ? n < r.group_count
        ? (n === 2 ? "First and last of " : "Showing " + n + " of ") +
          plural(r.group_count, "season")
        : ""
      : trials && n === r.group_count
        ? ""
        : sole
          ? sole + "."
          : (a.subjects ? "Comparison · " : "Unranked · ") +
            (n < r.group_count ? "Showing " + n + " of " : "") +
            plural(
              r.group_count,
              subject + (years ? " season" : splits ? " split" : ""),
            );
  const chart =
    (!trials || a.complete) &&
    rows.length > 1 &&
    measures.some((m) =>
      rows.slice(0, 12).some((x) => x.values[m.key].raw != null),
    )
      ? (chronological ?? rows).slice(0, 12)
      : undefined;
  return {
    chronological,
    heading,
    scope,
    line,
    chart,
    splits,
    featured,
    drills: a.whole && !ratings && !trials ? rows : undefined,
    standalone: [heading, sole ?? line(r.group_count), ...scope]
      .filter(Boolean)
      .join(" · "),
  };
}

function calendar(a: Facts, key: "month" | "season") {
  const { source: r, scope: q } = a;
  if (!q) return;
  if (!a.whole)
    return { detail: undefined, gaps: undefined, gapLabel: undefined };
  if (!("view" in r)) {
    const series = chronology(r);
    if (series) return calendarGaps(r, series);
    return;
  }
  const periods = periodsInOrder(key, a.rows, (x) => x.groups[key]);
  if (!periods || !("kind" in q)) return;
  const stage = r.stages.find((x) => x.name === q.name);
  // An absent group is not a zero. Require complete, unrestricted
  // membership, no discarded rows and dates in the correct month to
  // distinguish a real absence from an unreported result.
  const certain =
    key === "month" &&
    stage?.complete &&
    stage.membership_complete &&
    stage.excluded &&
    Object.values(stage.excluded).every((n) => !n) &&
    (!q.end_season || q.end_season === q.season) &&
    !a.having.length &&
    !a.floors.length &&
    !q.game_ids?.length &&
    !q.period &&
    !q.window &&
    !q.compute?.length &&
    !a.steps.some((s) => "last" in s) &&
    a.rows.every((x) =>
      x.dates?.every((d) => d.slice(0, 7) === x.groups.month),
    );
  return missingPeriods(
    key,
    periods,
    certain ? calendarBounds(q, r.cutoff, periods) : undefined,
    noGamesLabel({ ...q, steps: a.steps }, false),
    a.complete ? q : undefined,
  );
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function pointsFor(a: Facts, key: Dimension, pool: RankPopulation) {
  const ranked = !!a.rank;
  let samples = a.rows;
  if (ranked) {
    if (
      samples.some((x) => {
        if (pool?.unranked.has(x)) return false;
        const p = a.standings?.get(x.row);
        return (
          !p?.certain ||
          !p.tiesCertain ||
          !p.position ||
          !p.tied ||
          p.position !== x.row.rank ||
          p.tied !== x.row.tied
        );
      })
    )
      return;
    samples = [...samples].sort(
      (x, y) => (x.row.rank ?? Infinity) - (y.row.rank ?? Infinity),
    );
  } else if (key !== "opponent") {
    const byTime = periodsInOrder(key, samples, (x) => x.groups[key]);
    if (!byTime) return;
    samples = byTime.map((p) => p.row);
  }
  const points = samples.map((x) => ({
    x,
    label:
      key === "opponent"
        ? String(opponent(a, x) ?? "")
        : timeLabel(key, String(x.groups[key])),
  }));
  if (points.some((p) => !p.label)) return;
  const leaders = ranked ? points.filter((p) => p.x.row.rank === 1) : [];
  if (
    ranked &&
    (!leaders.length ||
      (leaders.some(({ x }) => x.row.tied !== leaders.length) &&
        !continuedFirst(a)) ||
      leaders.some(
        ({ x }) =>
          x.values[a.measures[0].key]?.raw !==
          leaders[0].x.values[a.measures[0].key]?.raw,
      ))
  )
    return;
  return { points, leaders };
}

// One named subject measured across independent samples. Ordering is
// a question choice. A list of opponents alone never requests a winner.
export function fieldAnswer(a: Facts, pool: RankPopulation, axis?: GroupAxis) {
  const { source: r, scope: q, rows, measures, subject } = a;
  const [c] = measures,
    [first] = rows;
  const dims = a.by.filter((k) => k !== subject),
    [dimension] = dims;
  const measured = a.purpose === "linked" ? sampleAxis(a) : undefined;
  const frame = measured?.frame;
  if (measured) axis = measured;
  const joint = axis?.key === "split" && !a.reduction ? axis : undefined;
  const regular =
    !axis &&
    dims.length === 1 &&
    (dimension === "opponent" ||
      dimension === "month" ||
      dimension === "season")
      ? dimension
      : undefined;
  const key = axis?.key ?? regular;
  // Ratios of two verified totals compare within each named sample.
  // Never pool them or infer an input from the reported quotient.
  const ratio =
    regular &&
    !a.rank &&
    measures.length === 1 &&
    c?.basis === "ratio" &&
    !!c.quotient &&
    subjectField(a, true) &&
    rows.every((x) => x.values[c.key]?.inputs && !x.values[c.key].uncertain);
  if (
    !q ||
    !first ||
    !c ||
    !a.uniqueDrills ||
    !r.complete ||
    !a.complete ||
    (r.offset && a.rank) ||
    (!a.whole && !a.rank && !validPage(a)) ||
    r.drill != null ||
    (!frame && a.purpose !== "ranking" && a.purpose !== "breakdown") ||
    a.ids.length !== 1 ||
    !key ||
    (q.basis && q.basis !== "game") ||
    (!axis && (a.period === "quarters" || a.period === "halves")) ||
    (!ratio &&
      ![
        "average",
        "fraction",
        "count",
        "record",
        "total",
        "median",
        "deviation",
      ].includes(c.basis)) ||
    rows.some(
      (x) =>
        !x.certain ||
        !x.games ||
        !Number.isSafeInteger(x.games) ||
        x.id !== a.ids[0] ||
        !x.name ||
        x.name !== first.name ||
        (regular && x.groups[regular] == null) ||
        (x.values[c.key]?.uncertain &&
          !(a.rank
            ? pool?.unranked.has(x)
            : x.values[c.key].noAttempts || x.values[c.key].intervals === 0)) ||
        (x.groups[subject] != null && x.groups[subject] !== x.id) ||
        ("keys" in x.row && !x.row.labels[subject]),
    ) ||
    (regular &&
      new Set(rows.map((x) => x.groups[regular])).size !== rows.length)
  )
    return;
  if ("calculation" in q) {
    if (
      q.analysis?.within.length ||
      q.calculation === "games" ||
      q.sequence ||
      (q.split_by_player && !joint) ||
      (q.limit && !q.rank) ||
      (q.analysis?.rank_by && q.analysis.rank_by !== c.key)
    )
      return;
  } else if (
    (q.window && !frame) ||
    q.shots ||
    !("view" in r) ||
    r.support ||
    (r.request.stages.length !== 1 &&
      !a.opened &&
      !a.reduction &&
      !a.outputs?.projection) ||
    (q.rank &&
      (q.rank.within?.length ||
        q.rank.focus_id ||
        q.rank.percentile ||
        q.rank.weight ||
        q.rank.column !== c.key ||
        !r.rank_complete)) ||
    r.stages.some(
      (s) => !s.complete || !s.membership_complete || s.rank_complete === false,
    )
  )
    return;
  const series = axis
    ? frame && a.rank
      ? rankedAxis(a, axis)
      : samplesByAxis(a, axis)
    : regular
      ? pointsFor(a, regular, pool)
      : undefined;
  if (!series) return;
  const { points, leaders } = series;
  const tied = leaders[0]?.x.row.tied ?? 0;
  // A breakdown has no "best" row. Choose a stable, explicitly labeled
  // alphabetical excerpt within the loaded page. Leave the evidence order,
  // chart and original drill positions alone.
  const examples =
    regular === "opponent" && !a.rank
      ? {
          page: !a.whole,
          entries: [...points].sort((u, v) =>
            u.label.localeCompare(v.label, "en"),
          ),
        }
      : undefined;
  const calendarKey =
    regular && regular !== "opponent" && !a.rank ? regular : undefined;
  const preview = joint?.peer ? splitPreview(a, points) : undefined;
  const crossed =
    joint && a.whole && dims.find((k) => k === "month" || k === "season");
  const periods =
    crossed &&
    periodsInOrder(
      crossed,
      [...new Set(rows.map((x) => x.groups[crossed]))],
      (key) => key,
    );
  const time = calendarKey
    ? calendar(a, calendarKey)
    : crossed && periods
      ? missingPeriods(
          crossed,
          periods,
          undefined,
          "",
          a.complete ? q : undefined,
        )
      : undefined;
  if (calendarKey && !time) return;
  const who = first.name;
  const unit = c.basis === "record" ? "Record" : c.label;
  const field = metricLabels[c.metric as Metric]?.toLowerCase();
  const average =
    axis &&
    a.period &&
    !joint &&
    field &&
    c.basis === "average" &&
    !c.derived &&
    !c.perMinutes &&
    !c.combination;
  const labelFor = (i: number) =>
    (joint || frame?.clock) && !a.period
      ? measures[i].label
      : periodMetric(a, i);
  const paired =
    (axis?.order || joint || frame?.clock) &&
    measures.length === 2 &&
    measures.every(
      (m, i) =>
        m.basis === "average" &&
        !m.derived &&
        !m.perMinutes &&
        rows.every((x) => !x.values[m.key].uncertain) &&
        labelFor(i).length <= 5,
    );
  const playoff = key === "round" || key === "series";
  const overviewLine =
    regular ||
    frame ||
    playoff ||
    joint ||
    key === "team" ||
    (!a.period && !paired)
      ? groupLine(a, !!frame?.clock)
      : undefined;
  const compact = paired
    ? measures.map((m, i) => ({
        key: m.key,
        label: labelFor(i),
        read: (x: Sample) => ({
          value: x.values[m.key].text,
          detail: undefined,
        }),
      }))
    : overviewLine?.columns;
  const running = frame?.clock?.mode === "running" && !a.rank && key === "date";
  // A ranked line may include other credits. Only the requested
  // sort measure establishes the position (or the tie).
  const rankedLabel =
    a.rank && !a.period && a.rankingBy?.key === c.key
      ? c.basis === "total" && !c.derived
        ? (a.rank === "asc" ? "Fewest " : "Most ") + (field ?? rankedUnit(c))
        : a.rankingBy.title
      : undefined;
  const heading = rankedLabel
    ? rankedLabel + " by " + (axis?.title ?? key)
    : compact && axis && (axis.key === "half" || axis.key === "quarter")
      ? (axis.key === "quarter" ? "Quarter" : "Half") + " averages"
      : (a.rank ? (a.rank === "asc" ? "Lowest " : "Highest ") : "") +
        (running ? "Running " : "") +
        (compact && !a.rank
          ? (paired && (joint || frame?.clock) && a.period ? "Average " : "") +
            (overviewLine?.title ??
              new Intl.ListFormat("en").format(compact.map((f) => f.label)))
          : average
            ? "Average " + field
            : unit) +
        (running ? "" : " by " + (axis?.title ?? key));
  const scope = scopeParts(a).filter(
    (v) =>
      !running || v !== windowDescription(frame.clock!, !!a.steps.length).title,
  );
  if (frame?.denominator) scope.push(frame.denominator);
  const peer = joint?.peer && "With and without " + joint.peer;
  const cutoff =
    a.rankingBy?.limit &&
    regular &&
    cutoffGroup(
      a,
      points.map((p) => p.x),
      regular,
    );
  if (a.rankingBy?.limit) {
    const fieldSize = regular && qualifiedBeforeLimit(a, regular);
    if (fieldSize) scope.push(fieldSize);
    scope.push(cutoff || a.rankingBy.limit);
  }
  const [best] = leaders;
  const shared = tied > 1 ? tied + " tied for first" : undefined;
  // Only the ranked value is shared. The accompanying credits and
  // denominators still belong to the individual samples in the list.
  const tie =
    frame && shared
      ? {
          caption: shared,
          reading: { value: best.x.values[c.key].text, unit: c.label },
        }
      : undefined;
  if (shared && !tie) scope.push(shared);
  const season = scope[0];
  const subjectName =
    subject === "team" && !who.startsWith("The ") && !/^[A-Z]{2,4}$/.test(who)
      ? "The " + who
      : who;
  const parts =
    !a.period &&
    !a.floors.length &&
    !a.having.length &&
    !(subject === "team" ? q.player_ids : q.team_ids)?.length &&
    !q.start_date &&
    !q.end_date &&
    !q.opponent_ids?.length &&
    !q.game_ids?.length &&
    !("calculation" in q && (q.minimum > 1 || q.min_attempts)) &&
    sampleParts(a.steps, { identities: a.identities });
  // Put a compact venue or outcome on the card itself. Other surfaces
  // pair the basic heading with the full ordered scope.
  const headerSample =
    !a.rank &&
    regular &&
    parts &&
    a.steps.length &&
    a.steps.every((s) => "wl" in s || "venue" in s) &&
    !q.game_ids?.length &&
    scope.length === 2
      ? parts.noun
      : undefined;
  const cardScope = headerSample ? [season] : scope;
  const during =
    best?.x.dates &&
    (key === "opponent" ? "Games vs " + best.label + " · " : "Games · ") +
      dateSpan(...best.x.dates);
  const overall =
    joint || key === "team"
      ? !joint?.peer && partitionOverview(a, "split", who)
      : !a.rank &&
        (regular || playoff) &&
        (("view" in r ? undefined : groupSample(r, who)) ??
          (regular && partitionOverview(a, regular, who)));
  const reading = best?.x.values[c.key];
  const games = best && plural(best.x.games!, "game");
  const opposing = key === "opponent";
  const against =
    best &&
    (opposing
      ? "against " +
        clubName(teamSubject(best.x.groups.opponent, best.label, q))
      : "in " + best.label);
  const leaderTag =
    best &&
    (rankedLabel ?? (a.rank === "asc" ? "Lowest " : "Highest ") + c.label) +
      (frame?.clock
        ? " · " + windowDescription(frame.clock, !!a.steps.length).title
        : " by " + (axis?.title ?? key)) +
      " · " +
      (opposing ? "vs " : "") +
      best.label;
  const score =
    reading &&
    teamFieldLine(
      c,
      subjectName,
      subject === "team",
      reading,
      undefined,
      best?.x.games,
    );
  const shooting =
    reading &&
    !c.perMinutes &&
    !c.derived &&
    (c.basis === "average" || c.basis === "total") &&
    shootingPhrase(c.metric, reading.text, c.basis);
  const observation =
    reading &&
    !a.period &&
    (shooting
      ? shooting.verb.trimStart() + shooting.figure
      : c.basis === "fraction" && shot[c.metric]
        ? "shot " + reading.text + " " + shot[c.metric]
        : field && c.basis === "average"
          ? "averaged " +
            reading.text +
            " " +
            field +
            (c.perMinutes ? " " + minuteRate(c.perMinutes) : "")
          : field && c.basis === "total"
            ? "totaled " + reading.text + " " + field
            : undefined);
  const after = frame?.clock?.after;
  const part =
    after?.length &&
    sampleParts(
      after,
      { identities: a.identities },
      undefined,
      subject === "team",
    );
  const qualified =
    part &&
    best &&
    [sampleCount(best.x.games!, part.noun), part.suffix]
      .filter(Boolean)
      .join(" ");
  const chosenFrom = a.steps.length ? countedSample(a) : undefined;
  const measuredLead =
    frame &&
    !a.period &&
    tied === 1 &&
    observation &&
    !score &&
    (best.x.games === 1 && frame.clock
      ? "Only " + (qualified || games) + " counted in this stretch."
      : subjectName + " " + observation + " in " + (qualified || games) + ".");
  const leader =
    measuredLead ||
    (tied === 1 &&
    !frame &&
    (observation || (score && !a.period)) &&
    !(q.end_season && q.end_season !== q.season)
      ? (score
          ? [score.start, score.emphasis].join(" ")
          : subjectName + " " + observation) +
        " in " +
        (chosenFrom && chosenFrom.noun !== "games"
          ? sampleCount(best.x.games!, chosenFrom.noun)
          : shooting && c.basis === "average" && opposing
            ? plural(best.x.games!, "matchup")
            : games) +
        (chosenFrom?.suffix && !opposing ? " " + chosenFrom.suffix : "") +
        " " +
        against +
        " during the " +
        season +
        "."
      : undefined);
  // The headline names a record. Say whose games it was chosen from.
  const clock = frame?.clock;
  const extent = clock
    ? clock.after?.length ||
      clock.min_age != null ||
      clock.max_age != null ||
      clock.max_gap != null ||
      // Separate clocks never see a stretch that crosses their reset.
      (clock.reset && clock.reset !== "sample" && q.end_season) ||
      clock.mode !== "rolling"
      ? undefined
      : clock.clock === "team"
        ? "stretch of " + clock.size + " team games"
        : clock.size +
          "-" +
          (clock.clock === "calendar" ? "day" : "game") +
          " stretch"
    : key === "month" || key === "opponent" || key === "season"
      ? key
      : undefined;
  const limits = conditionPhrase(a);
  const claim =
    leader &&
    !(opposing && limits.includes("against")) &&
    best &&
    extent &&
    a.rank &&
    a.ids.length === 1 &&
    !(best.x.games === 1 && frame?.clock)
      ? " That was " +
        (subject === "team"
          ? "their"
          : (surname(who) ?? who).replace(/s?$/, (s) => (s ? "s’" : "’s"))) +
        " " +
        (
          rankedLabel ?? (a.rank === "asc" ? "Lowest " : "Highest ") + c.label
        ).replace(/^[A-Z](?=[a-z])/, (s) => s.toLowerCase()) +
        (extent === "opponent" ? " against any " : " in any ") +
        (a.floors.length ||
        a.having.length ||
        ("calculation" in q && (q.minimum > 1 || q.min_attempts))
          ? "qualifying "
          : "") +
        extent +
        limits +
        (frame ? searchedSeasons(q, key === "season") : "") +
        "."
      : "";
  const all = overall && overall.kind === "overall" ? overall : undefined;
  const count =
    !frame?.clock &&
    !a.rank &&
    (!("view" in r)
      ? r.qualified?.games === r.qualified?.performances && r.qualified?.games
      : a.whole && points.reduce((n, p) => n + p.x.games!, 0));
  const matches =
    count &&
    parts &&
    [sampleCount(count, parts.noun), parts.suffix].filter(Boolean).join(" ");
  const overview =
    joint || (axis && !a.period && key !== "team")
      ? undefined
      : matches && key === "opponent"
        ? subjectName +
          " faced " +
          plural(r.group_count, key) +
          " in " +
          matches
        : matches
          ? matches + " across " + plural(r.group_count, key)
          : undefined;
  const oneGroup =
    parts &&
    axis &&
    points.length === 1 &&
    a.whole &&
    !a.steps.length &&
    !a.unresolved.length &&
    (key === "conference" || key === "division" || key === "position");
  const story = a.reduction
    ? a.reduction.finding?.(subjectName, points)
    : oneGroup && matches
      ? "All " +
        matches +
        " in this sample " +
        (key === "position"
          ? "are listed at " + points[0].label
          : "were in the " +
            points[0].label +
            (key === "conference" ? "ern Conference" : " Division")) +
        " during the " +
        season +
        "."
      : all?.context
        ? all.line +
          (q.end_season || all.dates ? "." : " during the " + season + ".")
        : overview && !q.end_season && !a.unresolved.length
          ? key === "opponent"
            ? overview + " during the " + season + "."
            : subjectName +
              (parts && parts.noun === "games" ? " played " : " had ") +
              overview +
              " during the " +
              season +
              "."
          : undefined;
  const orderedScope =
    frame?.clock && tied === 1
      ? cardScope.filter(
          (x) => x !== windowDescription(frame.clock!, !!a.steps.length).title,
        )
      : cardScope;
  const cardConditions = orderedScope.filter(
    (item) =>
      !(
        frame &&
        best &&
        tied === 1 &&
        a.rankingBy?.cutoff === 1 &&
        item === a.rankingBy.limit
      ),
  );
  const note = a.reduction
    ? cardScope
    : leader
      ? frame
        ? cardConditions
        : scope.slice(1)
      : story
        ? q.end_season || all?.dates
          ? [season]
          : []
        : cardScope;
  const summary = best
    ? [tied === 1 && (qualified || games), ...cardConditions]
        .filter(Boolean)
        .join(" · ")
    : (all?.context ?? cardScope.join(" · "));
  const art =
    (tied === 1 && best?.x.art) ||
    a.groupIdentity ||
    (a.whole && !a.rank ? sharedArt(rows) : { person: first.art.person });
  const averages = c.basis === "fraction" || c.basis === "average" || !!ratio;
  const small = averages && leaders.some((p) => p.x.games! < 5);
  const floor =
    a.floors.some(
      (x) => x.stat === "games" && x.by.some((field) => field === key),
    ) || a.having.some((x) => x.column === "games");
  const explained =
    a.whole &&
    rows.some((x) => x.values[c.key]?.noAttempts) &&
    undefinedRate(r, c);
  const notices = a.notices.filter(
    (n) =>
      !(frame && tagged(r, n, "bands", "age_window", "age", "calendar")) &&
      !(cutoff && cutoffTies(n, r)) &&
      n !== pool?.explained &&
      n !== explained &&
      (!tagged(r, n, "one_game") || (!a.whole && !frame?.clock && !examples)),
  );
  const absent = a.reduction && omittedSample(a);
  if (absent) notices.push(absent);
  if (frame?.explanation) notices.push(frame.explanation);
  if (joint?.peer && subject === "player")
    notices.push(
      "With means both appeared for the same team in the same game.",
    );
  if (small)
    notices.unshift(
      [
        "Small sample",
        key === "opponent" && !floor && "No minimum games per opponent",
      ]
        .filter(Boolean)
        .join(" · "),
    );
  if (examples?.page) {
    const single = points.filter((p) => p.x.games === 1).map((p) => p.label);
    if (single.length) {
      const names = new Intl.ListFormat("en").format(single.slice(0, 2));
      notices.push(
        single.length > 2
          ? "Single-game samples on this page include " + names + "."
          : names +
              (single.length === 1
                ? " has a single game."
                : " each have a single game."),
      );
    } else if (a.notices.some((n) => tagged(r, n, "one_game")))
      notices.push(
        "At least one opponent in the full table has a single game.",
      );
  }
  if (
    averages &&
    a.whole &&
    !small &&
    points.some((p) => p.x.games === 1) &&
    ((!time && !joint) || points.length > 4)
  ) {
    const singles = points.filter(({ x }) => x.games === 1);
    const examples = singles.slice(0, 2).map((v) => v.label);
    notices.push(
      singles.length <= 2
        ? new Intl.ListFormat("en").format(examples) +
            (singles.length === 1
              ? " has a single game."
              : " each have a single game.")
        : plural(singles.length, key === "opponent" ? "opponent" : "sample") +
            " with a single game in the full breakdown.",
    );
  }
  const extras =
    overviewLine?.extras ?? measures.slice(compact ? 2 : 1).map((c) => c.label);

  if (pool?.note) notices.push(pool.note);
  const lead = tied === 1 && best?.x;
  const second =
    lead && points.find((p) => p.x.row.rank === 2 && p.x.row.tied === 1);
  const runner =
    second &&
    [
      "Second",
      second.label,
      second.x.values[c.key].text +
        " " +
        c.label +
        " in " +
        plural(second.x.games!, "game"),
      attemptsLabel(second.x, c),
    ]
      .filter(Boolean)
      .join(" · ");
  const standalone = [
    who,
    heading,
    peer,
    ...scope,
    tie?.caption,
    time?.detail,
    pool?.note,
    absent,
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    key,
    clock: frame?.clock,
    joint,
    peer,
    runningPage:
      frame?.clock?.mode === "running" && !a.rank && frame.fields
        ? runningPage(
            points,
            frame.fields.filter((k) => k !== a.subject && k !== "window"),
            r.group_count,
          )
        : undefined,
    leadReadings: lead
      ? (paired && frame?.clock ? measures : [c]).map((m) => ({
          value: lead.values[m.key].text,
          unit: m.label,
        }))
      : [],
    preview,
    examples,
    who,
    art,
    heading,
    cardHeading: !headerSample
      ? heading
      : parts &&
          c.basis === "record" &&
          a.steps.length === 1 &&
          "venue" in a.steps[0] &&
          !compact
        ? cap(parts.tag) + " record by " + (axis?.title ?? key)
        : heading + " in " + headerSample,
    cardScope: cardScope.join(" · "),
    points,
    chart:
      points.length > 1 &&
      measures.some((m) => rows.some((x) => !x.values[m.key].uncertain)),
    leaders,
    tied,
    tie,
    time,
    c,
    summary,
    scope: [...scope, tie?.caption].filter(Boolean).join(" · "),
    standalone,
    during: frame?.clock ? undefined : during,
    against,
    leaderTag,
    volume: lead ? sampleBasis(lead, [c]) || undefined : undefined,
    runner,
    lead,
    notices,
    extras,
    caption: axis?.caption ?? cap(key),
    compact:
      compact ??
      (joint || frame || ratio
        ? [
            {
              key: c.key,
              label: c.label,
              read: (x: Sample) => ({
                value: x.values[c.key].noAttempts ?? x.values[c.key].text,
                detail: ratio ? sampleBasis(x, [c], true) : attemptsLabel(x, c),
              }),
            },
          ]
        : undefined),
    line: !!overviewLine || !!joint || !!ratio || (!!frame && tied !== 1),
    showAll:
      !!time || (!!axis && !frame?.clock && (!playoff || points.length <= 5)),
    story: leader ? leader + claim : story,
    note: note.join(" · "),
    names: new Map(points.map(({ x, label }) => [x.drill, label])),
  };
}

// No output row does not imply zero games or zero production. A floor,
// an undefined rate or an aggregate filter can remove a whole field.
// No confirmed games is distinct from no games. A possible entrant
// must be the single requested subject, before ranking or aggregation.
function pendingGames(a: Facts) {
  const { source: r, scope: q, subject, ids } = a;
  const n = a.coverage.excluded;
  if (
    !q ||
    !r.generation ||
    r.complete !== false ||
    a.purpose !== "empty" ||
    ids.length !== 1 ||
    a.by.join() !== subject ||
    a.rank ||
    a.period ||
    a.floors.length ||
    a.having.length ||
    q.game_ids?.length ||
    !n ||
    !Number.isSafeInteger(n) ||
    n < 1
  )
    return;
  if ("view" in r) {
    const [candidate] = r.possible_entrants ?? [];
    const m = r.stages[0];
    if (
      !candidate ||
      r.possible_entrants.length !== 1 ||
      r.additional_possible_groups !== 1 ||
      r.withheld?.length ||
      candidate.keys[subject] !== ids[0] ||
      !candidate.labels[subject] ||
      r.request.stages.length !== 1 ||
      r.stages.length !== 1 ||
      m.kind !== "games" ||
      m.groups ||
      m.name !== r.view ||
      m.excluded.minimum_or_keys ||
      m.excluded.calculated_filters ||
      !("kind" in q) ||
      q.window ||
      q.rank
    )
      return;
    return { n, name: String(candidate.labels[subject]) };
  }
  if (
    !("calculation" in q) ||
    q.analysis ||
    q.rank ||
    q.minimum !== 1 ||
    q.min_attempts ||
    r.context_only ||
    r.counterpart ||
    r.matched?.performances !== 0 ||
    r.qualified?.performances
  )
    return;
  return { n };
}
export function emptyField(a: Facts) {
  const { source: r, scope: q, subject, by, ids, rank } = a;
  if (a.purpose === "empty" && !a.coverage.excluded && subjectField(a)) {
    return {
      title: subject === "team" ? "No teams qualified" : "No players qualified",
      who: "",
      finding: a.measures.map((m) => m.label).join(" · ") + " by " + subject,
      scope: scopeParts(a).join(" · "),
      notices: a.notices,
    };
  }
  const exclusions = a.coverage.excluded ?? 0;
  // A floor may eliminate all verified appearances before any team
  // or split can be formed. Exclusions do not establish a true zero.
  if (
    a.purpose === "empty" &&
    !("view" in r) &&
    appearanceGroups(r.request) &&
    a.generation &&
    !r.offset &&
    !r.has_more &&
    r.drill == null &&
    r.group_count === 0 &&
    !r.rows.length &&
    r.qualified.performances === 0 &&
    !a.ids.length &&
    (a.complete ||
      (r.complete === false &&
        Number.isSafeInteger(exclusions) &&
        exclusions > 0))
  ) {
    const open = !a.complete;
    return {
      title: open ? "No confirmed qualifiers" : "No qualifying appearances",
      who: "",
      finding:
        a.measures.map((m) => m.label).join(" · ") +
        " by " +
        by.map((k) => (k === "outcome" ? "result" : k)).join(" and "),
      scope: [...scopeParts(a), a.rankingBy?.limit].filter(Boolean).join(" · "),
      notices: open
        ? [
            plural(exclusions, "unresolved player-game record") +
              " could affect qualification.",
            ...a.notices.filter(
              (n) =>
                !excludedNote(r, n, exclusions) &&
                !tagged(r, n, "provisional_order"),
            ),
          ]
        : a.notices,
    };
  }
  const pending = pendingGames(a);
  if (
    a.purpose !== "empty" ||
    !q ||
    (!pending && (!a.complete || a.coverage.excluded || !r.complete)) ||
    r.offset ||
    r.has_more ||
    r.drill != null ||
    (ids.length !== 1 && !a.absence) ||
    by[0] !== subject ||
    by.length > 2 ||
    (by.length === 2 && !["opponent", "month", "season"].includes(by[1])) ||
    (q.basis && q.basis !== "game") ||
    ("view" in r &&
      ((r.request.stages.length !== 1 && !a.opened) || r.support)) ||
    ("kind" in q
      ? (q.window && !a.emptyWindow) ||
        q.member ||
        q.shots ||
        q.opposed ||
        q.bands?.length ||
        q.grid ||
        q.subtotals?.length ||
        (q.compute?.length && !a.measures.every(described)) ||
        q.rank?.focus_id ||
        q.rank?.within?.length
      : q.sequence ||
        q.matchup ||
        q.split_by_player ||
        q.court_minutes ||
        q.analysis?.within.length ||
        (!(q.calculation === "count" && a.absence) &&
          !(
            pending &&
            (q.calculation === "record" || q.calculation === "count")
          ) &&
          !["average", "total", "rate", "games"].includes(q.calculation))) ||
    !a.measures.length
  )
    return;
  const id = ids[0],
    team = subject === "team";
  const label =
    a.absence?.who ||
    pending?.name ||
    a.identities?.[team ? "teams" : "players"].find((p) => p.id === id)?.name ||
    (team && "kind" in q && studyTeam(id, q)) ||
    (team ? "Selected team" : "Selected player") + " · name unavailable";
  const who = team ? teamSubject(id, label, q) : label;
  const group = by[1];
  const title = pending
    ? "No confirmed games"
    : a.absence?.zero
      ? "0 matching games each"
      : group
        ? "No qualifying " + group + "s"
        : "No qualifying result";
  const finding =
    !group &&
    !rank &&
    (a.measures[0].basis === "record" ||
      finalRecord(a.measures.map((c) => c.key)))
      ? "Win–loss record"
      : (rank === "desc" ? "Highest " : rank === "asc" ? "Lowest " : "") +
        a.measures.map((m) => m.label).join(" · ") +
        (group ? " by " + group : "");
  return {
    title,
    who,
    finding,
    scope: scopeParts(a).join(" · "),
    notices: pending
      ? [
          plural(pending.n, "unresolved game") + " may qualify.",
          ...[missingRest(a.steps)].filter((n): n is string => !!n),
          ...a.notices.filter(
            (note) =>
              !excludedNote(r, note, pending.n) &&
              !tagged(r, note, "changing_membership"),
          ),
        ]
      : a.notices.filter(
          (n) => !a.emptyWindow || !windowNote(r, n, a.emptyWindow),
        ),
  };
}
