import { clubStageLabels, clubSummary, emptySeries } from "./clubSummary";
import { leagueLine } from "./leagueLine";
import { groupSummary } from "./groupSummary";
import { matchedOverview } from "./changeRank";
import { studyDirectory } from "../../lib/studies";
import { conflictingShots, isShooting } from "../../lib/shooting";
import { courtSamples } from "./court";
import { playerName } from "../../lib/search";
import {
  validSubjects,
  distinctPresence,
  validCreditScope,
} from "../../api/searchEvidence";
import { emptyMilestone } from "./studyBoundary";
import { groupArt } from "./artwork";
import { gameSummary } from "./gameSummary";
import { observedField } from "./observedField";
import { countFinding } from "./countedOutcome";
import { namedGroups } from "./namedGroups";
import { seasonRatings, singleRating } from "./seasonRating";
import { personalMark } from "./personalMark";
import { performance } from "../../lib/performance";
import { gameActor } from "./performance";
import { focusRank, absentFocus } from "./rankFocus";
import { tagged } from "../../api/notes";
import { gamePage, planGame } from "./gameFinding";
import { pooledShots, poolListing } from "./studyPool";
import { summarySample, periodEvidence, streakSample } from "./singleSample";
import { frequencySample } from "./studySample";
import { windowRule, selectedWindow, type SelectedWindow } from "./studyWindow";
import { verifiedCompanion } from "./split";
import { provisionalSamples } from "./provisional";
import { distinctTally, cohortFinding } from "./answerTally";
import { confirmedZero } from "./noGames";
import { completePopulation } from "../../lib/collection";
import { groupAxis } from "./groupAxes";
import {
  periodScoring,
  periodResult,
  consistentPeriods,
  periodLines,
  recordMeasures,
} from "./outcome";
import {
  countPartition,
  countsPresence,
  presenceGroups,
  splitLabels,
  splitContrast,
} from "./answerSplit";
import { matchupAnswer } from "./answerMatchup";
import { openedSource, sourceCutoff } from "../../lib/studyGames";
import { linkedSamples } from "./linkedSamples";
import {
  rankIntent,
  standingsFor,
  standing,
  contradictoryOrder,
} from "./rankIntent";
import { confirmedCutoff, rankPopulation } from "./rankPopulation";
import { outcomeStreak } from "../../lib/gameOrder";
import { streakAnswer } from "./answerStreak";
import { inspectedSample } from "./answerInspection";
import { qualifyingFloors } from "../../lib/statLines";
import { selectedDate, seriesAnswer } from "./answerSeries";
import { studyMeasures } from "./studyCard";
import {
  teamSubject,
  historicalTeam,
  seasonDirectory,
} from "../../lib/studyTeams";
import { name as studyIdentity } from "../../lib/studyDisplay";
import { rankedAnswer } from "./answerRank";
import { emptyField, fieldAnswer, unrankedListing } from "./answerField";
import { groupedFloors, meetings, comparisonDescription } from "./answerScope";
import { studyNames } from "./studyNames";
import { singleLine } from "./answerLine";
import type { Identities } from "../../api/search";
import {
  subjectOrder,
  tableOrder,
  teammateSplit,
} from "../../lib/groupDisplay";
import { routineNote, turnoverDefinition } from "./answerNotes";
import type { GameRequest, GameResult, ResultRow } from "../../api/search";
import type {
  GameStage,
  SearchResult,
  StudyResult,
  StudyRow,
} from "../../api/study";
import type { Subject } from "../../lib/artwork";
import { constantSubject, sampleKeys, openField } from "../../lib/search";
import {
  firstOperand,
  splitDimension,
  sideOrder,
} from "../../lib/splitDifference";
import { seriesArt, rowArt, studyArt } from "./artwork";
import {
  name,
  requestedColumns,
  statColumn,
  type Column,
} from "./boardColumns";
import {
  shootingProof,
  gameMeasures,
  studyMetrics,
  minuteBasis,
  type Measure,
  type Reading,
} from "./answerMeasures";
import {
  comparisons,
  pregameSample,
  comparisonHighs,
  comparisonLine,
  comparisonLayout,
  winsApart,
  gameLists,
  relativeChanges,
  displayPopulation,
  unshownSubjects,
} from "./answerComparison";

export type Scope = GameRequest | GameStage;
export type Sample = {
  row: ResultRow | StudyRow;
  performance?: import("../../api/search").Performance;
  drill: number;
  id?: number;
  name: string;
  art: Subject;
  groups: Record<string, string | number>;
  values: Record<string, Reading>;
  games?: number;
  window?: SelectedWindow;
  windowRule?: ReturnType<typeof windowRule>;
  minuteBasis?: string;
  record?: NonNullable<
    ReturnType<typeof import("../../lib/quantities").recordLine>
  >;
  dates: [string, string] | undefined;
  ids?: readonly string[];
  certain: boolean;
};
export type Purpose =
  | "single"
  | "list"
  | "comparison"
  | "split"
  | "difference"
  | "ranking"
  | "breakdown"
  | "streak"
  | "game"
  | "linked"
  | "frequency"
  | "matchup"
  | "empty";
const number = (v: unknown) => (typeof v === "number" ? v : undefined);
const dates = (a: unknown, b: unknown): Sample["dates"] =>
  typeof a === "string" && typeof b === "string" ? [a, b] : undefined;

function facts<Row extends StudyRow | ResultRow>(
  row: Row,
  index: number,
  columns: (Measure & { read: (row: Row) => Reading })[],
) {
  const e = row.evidence;
  const values = Object.fromEntries(columns.map((c) => [c.key, c.read(row)]));
  return {
    row,
    drill: row.drill_index ?? index,
    certain:
      !e ||
      (e.membership_complete &&
        e.eligibility_complete &&
        (!("sample" in row) || ("sample_complete" in e && e.sample_complete)) &&
        !e.uncertain_measures?.length &&
        !("outcomes" in e && e.outcomes?.length)),
    values,
    minuteBasis: minuteBasis(row, values, columns),
  };
}
function selectedClubs(r: SearchResult, q?: Scope) {
  if (!r.complete || !q?.end_season) return;
  if (!("view" in r)) return r.sample_clubs;
  if ("kind" in q)
    return r.stages.find(
      (t) => t.name === q.name && t.complete && t.membership_complete,
    )?.sample_clubs;
}
function games(r: GameResult, columns?: Column[]) {
  const q = r.request,
    subject = q.subject ?? "player";
  // Close labels need the same precision across the requested row
  // and its verified, optional context, including the chart.
  const other = verifiedCompanion(r);
  const implicit = constantSubject(r);
  const period = q.period ? periodEvidence(r) : undefined;
  const gameColumns =
    columns ??
    requestedColumns(
      r,
      other?.rows.length ? [...r.rows, ...other.rows] : r.rows,
    );
  const page = gamePage(r);
  const measures = gameMeasures(r, gameColumns, page.tally);
  // The compact line places GP beside the identity. Keep a requested
  // count as a separate reading without spending a second line slot.
  const credits =
    q.analysis?.measures?.includes("games") &&
    !measures.some((m) => m.key === "games")
      ? [...measures, ...gameMeasures(r, [statColumn("games")], page.tally)]
      : measures;
  const clubs = selectedClubs(r, q);
  const sample = (row: ResultRow, i: number): Sample => {
    const mark = performance(row, q);
    const franchise =
      subject === "team" &&
      historicalTeam(
        implicit?.subject.id ?? row.team_id,
        q,
        row.club && (q.rank || r.drill != null) ? [row.club] : clubs,
      );
    const dated =
      mark &&
      (mark.matches === 1 || ((q.rank || r.drill != null) && row.group?.game));
    return {
      performance: mark,
      ...facts(row, r.drill ?? (r.offset ?? 0) + i, credits),
      groups: implicit
        ? { ...row.group, [subject]: implicit.subject.id }
        : (row.group ?? {}),
      id:
        implicit?.subject.id ??
        number(subject === "player" ? row.player_id : row.team_id),
      name: franchise
        ? dated
          ? mark.team_abbr
          : franchise
        : (implicit?.subject.name ?? name(row)),
      art:
        implicit && subject === "player"
          ? { ...rowArt(row, q), person: implicit.subject.id }
          : rowArt(row, q),
      games: row.sample.performances,
      dates: dates(row.sample.start_date, row.sample.end_date),
      ids: row.game_ids,
      ...(!implicit && row.group?.game && row.group?.[subject] == null
        ? gameActor(mark, q)
        : undefined),
    };
  };
  const rows = r.rows.map(sample);
  // Optional context has its own definition and drill. Read its measures
  // once without adding a second subject, operand or member to the answer.
  const peer =
    other?.rows.length === 1 && rows.length === 1 && !q.split_by_player
      ? sample(other.rows[0], 0)
      : undefined;
  const companion =
    peer?.certain && peer.id && peer.id === rows[0].id ? peer : undefined;
  return {
    companion,
    complement: other && (!other.rows.length || companion) ? other : null,
    // These are the existing, distinct proofs for opening a direct log.
    // Keep them on this exact response. A new drill or collection page
    // must establish its own membership before showing games.
    gameSamples: {
      ...page,
      ordinary: !q.period && rows.length === 1 && summarySample(r),
      period: period?.target,
      unavailablePeriod: period?.unavailable,
      streak: q.sequence ? streakSample(r) : undefined,
    },
    gameColumns,
    credits,
    measures,
    rows,
    scope: q,
    by: implicit?.by ?? page.by,
    implicit: implicit?.dimension,
    rank: q.rank,
    floors:
      q.sequence || (q.basis && q.basis !== "game")
        ? (q.analysis?.minimums ?? [])
        : qualifyingFloors(q),
    having: q.analysis?.having ?? [],
  };
}

// An explicitly sorted study still carries the original zero-based drill
// positions. Restore those samples for the card, operands and chart. Leave
// the wire rows in display order for selection, paging and downloads.
function validPositions(r: StudyResult) {
  // A prefix can omit positions unless the visible order was changed.
  const seen = new Set<number>();
  return r.rows.every(({ drill_index }, index) => {
    if (drill_index == null && r.order_by && r.drill == null && !r.support)
      return false;
    const i = drill_index ?? r.drill ?? (r.offset ?? 0) + index;
    if (
      !Number.isSafeInteger(i) ||
      i < 0 ||
      i >= r.group_count ||
      seen.has(i) ||
      (r.drill != null && i !== r.drill)
    )
      return false;
    seen.add(i);
    return true;
  });
}

function study(r: StudyResult) {
  const stage = r.request.stages.find((s) => s.name === r.view);
  const frequency =
    !r.support && r.drill == null ? frequencySample(r) : undefined;
  const outputs = studyMeasures(r, frequency?.priority);
  const positioned = validPositions(r);
  const pool =
    positioned && stage?.kind === "summary" ? pooledShots(r) : undefined;
  const { projection, series } = outputs;
  const reduction =
    positioned && stage?.kind === "summary" ? gameSummary(r) : undefined;
  const scope =
    stage?.kind === "games"
      ? stage
      : (projection?.source ??
        reduction?.source ??
        pool?.source ??
        frequency?.source);
  const measures = reduction
    ? reduction.measures
    : pool
      ? [pool.measure]
      : studyMetrics(r, outputs);
  const report = seasonRatings(r, stage, measures);
  const subject =
    (series && ("team" as const)) ??
    outputs.changes?.subject ??
    frequency?.subject ??
    report?.subject ??
    scope?.subject ??
    "player";
  if (frequency)
    for (const measure of measures) {
      const label = frequency.headers.get(measure.key);
      if (label) measure.label = label;
      if (measure.key === frequency.rateKey) {
        measure.basis = "fraction";
        measure.unit = "fraction";
        const read = measure.read;
        measure.read = (row) =>
          row === frequency.identity
            ? {
                raw: frequency.summaryRate.rate,
                text: frequency.value,
                range: frequency.range,
                uncertain: !!frequency.range,
              }
            : read(row);
      }
    }
  const clubs = selectedClubs(r, scope);
  const project = (row: StudyRow, index: number): Sample => {
    const rule = scope?.window ? windowRule(scope, row) : undefined;
    const owner = series?.axis ?? subject;
    return {
      ...facts(row, index, measures),
      id: number(row.keys?.[owner]),
      name: series
        ? teamSubject(
            row.keys[owner],
            String(row.labels[owner] ?? ""),
            series.source,
          )
        : outputs.changes
          ? outputs.changes.label(row)
          : pool
            ? pool.labels.get(row)!
            : subject === "team" && (scope || report) && row.labels.team
              ? ((scope && !scope.rank && r.drill == null
                  ? historicalTeam(row.keys.team, scope, clubs)
                  : undefined) ??
                teamSubject(
                  row.keys.team,
                  String(row.labels.team),
                  scope ?? report!.stage,
                ))
              : String(
                  row.labels[subject] ?? Object.values(row.labels).join(" · "),
                ),
      art: series
        ? seriesArt(row, series.source, series.axis)
        : studyArt(row, scope ?? report?.stage, frequency?.games),
      performance: performance(row, scope),
      windowRule: rule,
      window: selectedWindow(rule, row),
      groups: row.keys ?? {},
      games: series
        ? number(row.values[series.games])
        : report
          ? number(row.context.games_played)
          : reduction || pool
            ? number(row.values[(reduction ?? pool)!.games])
            : (frequency?.games ??
              (outputs.games ? number(row.values.games) : undefined)),
      dates: outputs.endpoints
        ? dates(row.values.first_date, row.values.last_date)
        : undefined,
    };
  };
  const rows = r.rows.map((row, i) =>
    project(row, r.drill ?? (r.offset ?? 0) + i),
  );
  // A study can supply a compact set of leaders independently of
  // this page. They have no drill or selectable table position.
  const leaders =
    stage?.rank && r.leaders?.length && !r.support && r.drill == null
      ? r.leaders.map((row, i) => ({ ...project(row, -1 - i), drill: -1 - i }))
      : undefined;
  if (
    positioned &&
    r.order_by &&
    r.drill == null &&
    !r.support &&
    !r.has_more &&
    !r.offset &&
    rows.length === r.group_count
  )
    rows.sort((a, b) => a.drill - b.drill);
  return {
    measures,
    rows,
    leaders,
    scope,
    outputs,
    opened: openedSource(r),
    positioned,
    report,
    frequency,
    reduction,
    pool,
    by:
      scope && !frequency && !pool && !reduction
        ? sampleKeys(scope)
        : (r.stages?.find((s) => s.name === r.view)?.keys ?? []),
    rank: stage?.rank?.order,
    floors: scope?.minimums ?? [],
    having: stage?.having ?? [],
  };
}

type Source = ReturnType<typeof games> | ReturnType<typeof study>;
// A direct opposing-appearance stage is a comparison of two independent
// samples. Keep linked support, selected games and legacy undated rows
// with their existing evidence owners.
function opposedSamples(r: SearchResult, rows: Sample[], ids: number[]) {
  return (
    "view" in r &&
    r.request.stages.length === 1 &&
    r.drill == null &&
    !r.support &&
    !r.offset &&
    !r.has_more &&
    r.group_count === rows.length &&
    rows.length > 0 &&
    rows.length <= 2 &&
    ids.length === 2 &&
    ids[0] !== ids[1] &&
    new Set(rows.map((x) => x.id)).size === rows.length &&
    rows.every(
      (x) =>
        x.id &&
        ids.includes(x.id) &&
        x.groups.player === x.id &&
        !!x.dates &&
        "keys" in x.row &&
        typeof x.row.labels.player === "string" &&
        !!x.name.trim(),
    )
  );
}
function classify(
  r: SearchResult,
  { scope: q, by, rank, rows }: Source,
  ids: number[],
  split?: string | null,
): Purpose {
  if (!r.group_count && !r.rows.length) return "empty";
  if (!q) return "linked";
  if ("calculation" in q) {
    if (q.sequence) return "streak";
    if (q.matchup) return q.matchup.kind === "matrix" ? "matchup" : "frequency";
    if (q.court_minutes) return "linked";
    if (q.split_difference) return "difference";
    if (q.calculation === "high" || q.calculation === "low") {
      if (rank) return "ranking";
      return by.length === 1 &&
        by[0] === (q.subject ?? "player") &&
        ids.length > 1
        ? "comparison"
        : "game";
    }
    if (
      q.calculation === "average" &&
      !rank &&
      ids.length === 1 &&
      by.join() === "player" &&
      !q.analysis &&
      (q.metric === "double_double" || q.metric === "triple_double")
    )
      return "frequency";
  } else if (
    q.member ||
    q.boundary ||
    (q.opposed &&
      (rank ||
        q.window ||
        q.subject === "team" ||
        q.shots ||
        by.length !== 1 ||
        by[0] !== "player" ||
        !opposedSamples(r, rows, ids))) ||
    q.subtotals?.length ||
    q.bands?.length ||
    q.grid ||
    (q.window && !["first", "last"].includes(q.window.mode))
  )
    return "linked";
  if (rank) return "ranking";
  if (split && ids.length === 1) return "split";
  if (
    ids.length === 1 &&
    q.subject !== "team" &&
    by.length === 2 &&
    by.includes("player") &&
    by.includes("team") &&
    rows.length === 1 &&
    r.group_count === 1 &&
    rows[0].window?.unit === "team"
  )
    return "single";
  if (by.length !== 1 || by[0] !== (q.subject ?? "player")) return "breakdown";
  if (ids.length > 1) return "comparison";
  // A threshold filters a population, even when only one row survives.
  if (!ids.length && (r.group_count > 1 || openField(q))) return "breakdown";
  return "calculation" in q && q.calculation === "games" ? "list" : "single";
}

function organize(r: SearchResult, s: Source, lookup?: Identities) {
  const { scope: q, by, rows } = s;
  const report = "report" in s ? s.report : undefined;
  const series = "outputs" in s ? s.outputs.series : undefined;
  const changes = "outputs" in s ? s.outputs.changes : undefined;
  const frequency = "frequency" in s ? s.frequency : undefined;
  const subject =
    (series && ("team" as const)) ??
    changes?.subject ??
    frequency?.subject ??
    report?.subject ??
    q?.subject ??
    "player";
  const ids =
    series?.source.team_ids ??
    report?.stage.player_ids ??
    (subject === "team" ? q?.team_ids : q?.player_ids) ??
    [];
  const dimension =
    q && "calculation" in q
      ? q.split_by_player
        ? teammateSplit(q)
          ? "presence"
          : undefined
        : (splitDimension(q) ?? ("implicit" in s ? s.implicit : undefined))
      : by.length === 2 &&
          by[0] === subject &&
          ["venue", "outcome", "role"].includes(by[1])
        ? by[1]
        : undefined;
  const reduction = "reduction" in s ? s.reduction : undefined;
  const pool = "pool" in s ? s.pool : undefined;
  const purpose: Purpose = changes
    ? s.rank
      ? "ranking"
      : "linked"
    : report && rows.length
      ? s.rank
        ? "ranking"
        : !report.year || !ids.length
          ? "breakdown"
          : ids.length === 1
            ? "single"
            : "comparison"
      : pool || reduction
        ? "breakdown"
        : frequency
          ? "frequency"
          : classify(r, s, ids, dimension);
  const split = purpose === "split" || purpose === "difference";
  const subjects = purpose === "comparison";
  const requested: Measure[] = s.measures;
  const { measures, valid: validRecords } = recordMeasures(
    q,
    rows,
    requested,
    subjects || split,
  );
  const complete = completePopulation(r);
  const whole =
    !r.offset &&
    !r.has_more &&
    r.drill == null &&
    r.group_count === rows.length;
  const { identities: directory, missing: unresolved } =
    "view" in r
      ? studyNames(
          q && "kind" in q ? q : undefined,
          lookup,
          subjects && whole ? rows : undefined,
        )
      : { identities: r.identities, missing: [] };
  const identities = seasonDirectory(q, directory, selectedClubs(r, q));
  const distinct = subjects
    ? new Set(ids).size === ids.length &&
      ids.length === rows.length &&
      ids.every((id) => rows.filter((a) => a.id === id).length === 1)
    : split &&
      dimension &&
      new Set(rows.map((a) => a.groups[dimension])).size === rows.length &&
      rows.every((a) => a.id === ids[0] && a.groups[dimension] != null);
  const levels = sideOrder(dimension);
  const validSides =
    !split ||
    (!!dimension &&
      rows.every((x) =>
        dimension === "presence"
          ? x.groups.presence === "with" || x.groups.presence === "without"
          : !!levels?.includes(String(x.groups[dimension])),
      ));
  const index = new Map(rows.map((x) => [x.drill, x]));
  const uniqueDrills =
    (!("positioned" in s) || s.positioned) && index.size === rows.length;
  const validRows =
    validRecords &&
    validSides &&
    uniqueDrills &&
    rows.every(
      (a) =>
        a.certain &&
        consistentPeriods(a, requested) &&
        (!s.measures.some((c) => c.perMinutes) || !!a.minuteBasis) &&
        !!a.name &&
        (a.groups[subject] == null || a.groups[subject] === a.id) &&
        Number.isSafeInteger(a.games) &&
        a.games! > 0,
    );
  const verifiedRows = validRows && complete;
  const pregame =
    whole &&
    validRows &&
    ((subjects && distinct) ||
      (purpose === "single" &&
        ids.length === 1 &&
        rows.length === 1 &&
        rows[0].id === ids[0]))
      ? pregameSample(r, rows, measures)
      : undefined;
  const unshown =
    complete &&
    (subjects || purpose === "empty") &&
    by.length === 1 &&
    by[0] === subject
      ? unshownSubjects(r, ids, rows, subject, identities)
      : undefined;
  const verified =
    verifiedRows &&
    rows.every((x) =>
      requested.every((c) => x.values[c.key] && !x.values[c.key].uncertain),
    );
  // A verified absence of attempts answers a question about the
  // sample. It supplies no percentage, comparison or winning subject.
  const [rate] = requested;
  const noShots =
    whole &&
    verifiedRows &&
    rows.length > 0 &&
    (subjects || purpose === "single") &&
    requested.length === 1 &&
    !s.rank &&
    rate.basis === "fraction" &&
    isShooting(rate.metric) &&
    rate.metric !== "fta_rate" &&
    (!q?.basis || q.basis === "game") &&
    rows.every((x) => x.values[rate.key]?.noAttempts)
      ? { reason: "No " + rate.label + " · No attempts" }
      : undefined;
  const absence =
    whole && (verified || noShots) && unshown
      ? {
          ...unshown,
          notice:
            (unshown.zero
              ? "0 matching games for "
              : "No qualifying sample for ") +
            unshown.missing +
            ". No difference calculated.",
        }
      : undefined;
  const present = absence
    ? ids.filter((id) => rows.some((x) => x.id === id))
    : ids;
  const ordered =
    changes && !s.rank && whole
      ? subjectOrder(rows, changes.requested, (x) => x.id)
      : subjects
        ? subjectOrder(rows, present, (x) => x.id)
        : [...rows];
  if (pool) ordered.sort((x, y) => pool.ordinal(x) - pool.ordinal(y));
  if (split && dimension === "presence" && !("view" in r)) {
    const first = firstOperand(r.request);
    ordered.sort(
      (a, b) =>
        Number(b.groups.presence === first) -
        Number(a.groups.presence === first),
    );
  }
  const display = displayPopulation(r, rows);
  const comparable = verifiedRows && !!distinct && whole && display === "full";
  // A display subset can show its own figures. It must never inherit
  // a verdict, a missing-side assertion or a full population claim.
  const limited =
    display === "limited" &&
    verified &&
    (subjects
      ? ids.length === r.group_count &&
        new Set(ids).size === ids.length &&
        new Set(rows.map((x) => x.id)).size === rows.length &&
        rows.every((x) => x.id != null && ids.includes(x.id))
      : split && !!distinct && dimension !== "presence");
  // Keep a third venue in the evidence. Only a complete partition
  // identifies a home/road pair, irrespective of original drill order.
  const neutral =
    dimension === "venue" &&
    purpose === "split" &&
    comparable &&
    rows.length === 3 &&
    rows.find((x) => x.groups.venue === "neutral");
  const arranged = split && comparable && !!levels;
  if (arranged && dimension)
    ordered.sort(
      (a, b) =>
        levels.indexOf(String(a.groups[dimension])) -
        levels.indexOf(String(b.groups[dimension])),
    );
  const keys: readonly string[] = by;
  const originals = new Map(rows.map((x) => [x.row, x]));
  // Sort and page projections keep shallow references to the original
  // sample. A matching index alone could belong to another population.
  function locate(row: Sample["row"]) {
    const original = originals.get(row);
    if (original) return original;
    if (row.drill_index == null || !uniqueDrills) return;
    const x = index.get(row.drill_index);
    if (
      x &&
      ("sample" in row
        ? "sample" in x.row &&
          x.row.sample === row.sample &&
          x.row.group === row.group
        : "keys" in x.row &&
          x.row.keys === row.keys &&
          x.row.values === row.values)
    )
      return x;
  }
  // Keep the original method notes for What counted. On the face, show
  // only exceptions and qualifications not already stated by the scope.
  const encounter = meetings(q, ordered, subjects && comparable);
  const trialWarning = reduction?.fieldWarning;
  const notices = (r.notes ?? []).filter(
    (n) =>
      !routineNote(n, r) &&
      !(trialWarning && tagged(r, n, "marked_values", "unresolved_stage")) &&
      !pregame?.captionNotes.includes(n) &&
      !(
        encounter?.opposed &&
        subjects &&
        (comparable || absence) &&
        tagged(r, n, "opposed")
      ) &&
      !(!("view" in r) && outcomeStreak(r) && turnoverDefinition(r, n)) &&
      !(
        (keys.includes("game") ||
          (split && comparable && rows.some((x) => x.games === 1)) ||
          (purpose === "single" &&
            whole &&
            rows.length === 1 &&
            rows[0].certain &&
            rows[0].games === 1) ||
          (absence && rows.length === 1 && rows[0].games === 1) ||
          (r.drill != null &&
            rows.length === 1 &&
            rows[0].certain &&
            !!rows[0].games)) &&
        tagged(r, n, "one_game")
      ) &&
      !(
        tagged(r, n, "game_threshold") &&
        (reduction?.measures[0]?.metric === "frequency" ||
          q?.steps?.some(
            (x) => "stat" in x && x.min_value != null && !x.strict_min,
          ))
      ) &&
      !tagged(
        r,
        n,
        "pregame",
        "separate_samples",
        "period_basis",
        "period_activity",
      ),
  );
  if (trialWarning) notices.unshift(trialWarning);
  if (pregame) notices.unshift(subjects ? pregame.text : pregame.reason);
  if (
    q?.period &&
    (keys.includes("period_result") ||
      requested.some((c) => c.outcome && periodResult(c.outcome)))
  )
    notices.push(periodScoring(q.period));
  if (requested.some((c) => c.basis === "deviation"))
    notices.push(
      rows.some((x) => x.games === 1)
        ? "Population SD measures variation across these games. With one game, it is always zero."
        : "SD is the population standard deviation. A smaller number means less variation across these games.",
    );
  if (
    requested.some((c) => c.metric === "gap") &&
    q &&
    "kind" in q &&
    rows.some((x) => x.values.avg_gap?.intervals)
  ) {
    const grouped = by.some((k) => k !== subject);
    const frame = q.window;
    if (
      frame?.mode === "last" ||
      frame?.after?.length ||
      frame?.min_age != null ||
      frame?.max_age != null
    )
      notices.push(
        "Each gap starts at the previous qualifying game, which may fall outside this selection.",
      );
    else if (grouped)
      notices.push(
        by.includes("opponent")
          ? "Each gap starts at the previous selected game, even against another opponent."
          : "Each gap starts at the previous selected game, even in a different group.",
      );
    else if (
      requested.some(
        (c) => c.metric === "rest" || c.metric === "rest_advantage",
      )
    )
      notices.push(
        "Gap counts days between selected games. Rest counts days off between team games.",
      );
  }
  const presence =
    dimension === "presence" &&
    comparable &&
    !("view" in r) &&
    !!r.complete &&
    !!r.generation &&
    presenceGroups(r) &&
    (!countsPresence(r) || countPartition(r, rows, measures));
  const presenceLogs =
    presence &&
    rows.every(
      (x) =>
        x.dates &&
        "sample" in x.row &&
        (x.row.line || (!("view" in r) && countsPresence(r))) &&
        x.groups[subject] === x.id,
    );
  // A fully identified comparison can stand alone even if the result
  // has no dated log. Drill eligibility is checked independently.
  const splitTeammate =
    presence && !("view" in r)
      ? playerName(r.identities, r.request.split_by_player)
      : undefined;
  const groupIdentity =
    ids.length === 1 &&
    complete &&
    r.generation &&
    (!whole || !!s.rank) &&
    r.drill == null
      ? groupArt(r.group_club, q, subject, ids[0], rows)
      : undefined;
  const club = rows[0]?.art.team;
  const team =
    // One franchise can have two historical clubs. A partial page
    // needs the engine's whole-sample proof, even for one team ID.
    (whole || groupIdentity) && club && rows.every((x) => x.art.team === club)
      ? club
      : undefined;
  return {
    ...s,
    measures,
    requested,
    validRecords,
    validRows,
    verifiedRows,
    noShots,
    report,
    rankingBy: rankIntent(
      series?.stage ??
        q ??
        report?.stage ??
        changes?.stage ??
        ("outputs" in s ? s.outputs?.summary?.stage : undefined),
      measures,
      r.complete && r.drill == null ? r.group_count : undefined,
    ),
    standings: s.rank ? standingsFor(r, rows, locate) : undefined,
    leaders:
      "leaders" in s && s.leaders
        ? s.leaders.map((x) => standing(r, x))
        : undefined,
    groupedFloors: groupedFloors(subject, by, s.floors, q?.steps),
    shooting: shootingProof(r, measures, locate),
    locate,
    uniqueDrills,
    neutral: neutral || undefined,
    arranged,
    presenceLogs,
    splitTeammate,
    operands: neutral ? ordered.slice(0, 2) : ordered,
    by: keys,
    source: r,
    team,
    groupIdentity,
    notices,
    subject,
    ids,
    dimension,
    purpose,
    subjects,
    ordered,
    whole,
    complete,
    coverage: {
      cutoff: sourceCutoff(r),
      membership: r.membership_complete,
      rank: r.rank_complete,
      excluded:
        "view" in r
          ? r.stages.find((s) => s.name === r.view)?.excluded?.unresolved
          : r.excluded,
      possible:
        "view" in r
          ? r.possible_entrants?.map(studyIdentity)
          : r.possible_entrants,
      additional: r.additional_possible_groups,
    },
    meetings: encounter,
    namedSamples:
      purpose === "single"
        ? ids.length === 1 && rows.length === 1 && rows[0].id === ids[0]
        : (subjects || purpose === "split") && !!distinct && validSides,
    comparable,
    limited,
    absence,
    unshown,
    pregame,
    subset: limited || !!absence || (subjects && !!pregame),
    steps: q?.steps ?? [],
    period: q?.period,
    emptyWindow:
      purpose === "empty" && q && "kind" in q && q.window
        ? windowRule(q)
        : undefined,
    frequency,
    reduction,
    pool,
    outputs: "outputs" in s ? s.outputs : undefined,
    opened: "opened" in s ? s.opened : undefined,
    companion: "companion" in s ? s.companion : undefined,
    complement: "complement" in s ? s.complement : null,
    gameSamples: "gameSamples" in s ? s.gameSamples : undefined,
    gameColumns: "gameColumns" in s ? s.gameColumns : undefined,
    credits: "credits" in s ? s.credits : measures,
    generation: r.generation,
    identities,
    unresolved,
    notes: r.notes,
  };
}
export type EvidenceFacts = ReturnType<typeof organize>;
export type Facts = EvidenceFacts & {
  confirmed?: ReturnType<typeof confirmedCutoff>;
};

/** Shared by the card, export, table and chart. Keep rows in wire order
 * for drills. A different preference or evidence page changes no facts. */
export function answerFor(
  r: SearchResult,
  columns?: Column[],
  names?: Identities,
) {
  const source = "view" in r ? study(r) : games(r, columns);
  const directory = "view" in r ? studyDirectory(r, names) : undefined;
  const evidence = organize(r, source, directory);
  const facts = { ...evidence, confirmed: confirmedCutoff(evidence) };
  const wrongSubject = !validSubjects(r);
  const creditConflict =
    !validCreditScope(r) ||
    (!("view" in r) && !distinctPresence(r)) ||
    (facts.scope?.basis &&
      facts.scope.basis !== "game" &&
      facts.measures.some((c) => {
        const key = c.metric;
        if (c.derived || c.basis !== "fraction" || !isShooting(key))
          return false;
        return facts.rows.some((x) => {
          const v = x.values[c.key];
          return (
            v && !v.uncertain && conflictingShots(x.row, key, v.raw, v.inputs)
          );
        });
      }));
  const conflict = wrongSubject || creditConflict || contradictoryOrder(facts);
  const pair = linkedSamples(facts, directory);
  const linked = pair?.linked;
  const matchup = "view" in r ? undefined : matchupAnswer(r);
  const selected = selectedDate(facts);
  const axis = groupAxis(facts);
  const inspection = inspectedSample(facts, axis);
  const runs = streakAnswer(facts);
  const streak = runs?.line;
  const population = rankPopulation(facts);
  // A matched population of zero supports a game count. An empty
  // display after qualification or undefined shooting does not.
  const zero =
    facts.purpose === "empty" && !("view" in r)
      ? confirmedZero(r, facts.notices)
      : undefined;
  const multiAxis =
    !conflict &&
    facts.scope &&
    "kind" in facts.scope &&
    (facts.scope.grid ||
      facts.scope.subtotals?.length ||
      facts.scope.bands?.length);
  const grid = multiAxis ? observedField(facts) : undefined;
  const court = conflict || grid ? undefined : courtSamples(facts);
  if (court?.ordered) facts.ordered = court.ordered;
  const empty =
    court?.empty ??
    absentFocus(facts) ??
    population?.empty ??
    runs?.empty ??
    zero ??
    pair?.empty ??
    emptySeries(facts) ??
    emptyMilestone(facts) ??
    emptyField(facts);
  const focus =
    conflict || court
      ? undefined
      : (focusRank(facts) ??
        personalMark(facts) ??
        singleRating(facts) ??
        countFinding(facts));
  const matched = conflict ? undefined : matchedOverview(facts);
  const ranking =
    conflict || focus || court ? undefined : rankedAnswer(facts, population);
  // Opening a ranked result may reveal just one sample, many samples,
  // or a summary with no safe per-row drills. The latter can still have
  // comparison bars. A known log can still be useful without a trend.
  const rankedSamples =
    ranking &&
    !!facts.generation &&
    facts.whole &&
    facts.uniqueDrills &&
    facts.rows.every(
      ({ drill }) =>
        Number.isSafeInteger(drill) && drill >= 0 && drill < r.group_count,
    ) &&
    (facts.complete || facts.confirmed?.listed)
      ? facts.ordered.filter(
          (x) =>
            x.certain &&
            x.dates &&
            Number.isSafeInteger(x.games) &&
            x.games! > 0,
        )
      : undefined;
  const field =
    conflict || court ? undefined : fieldAnswer(facts, population, axis);
  const ordinary = !field
    ? (poolListing(facts) ?? unrankedListing(facts))
    : undefined;
  // Disjoint single-axis bands have a known denominator. Never let a
  // second, more general grid projection override their evidence order.
  const observed =
    !court && !field && !ordinary && !conflict
      ? multiAxis
        ? grid
        : observedField(facts)
      : undefined;
  const cohort = !conflict && "view" in r ? cohortFinding(r) : undefined;
  const tally = !conflict && "view" in r ? distinctTally(r) : undefined;
  const summary =
    !conflict && !cohort && !tally && !field && !ordinary && !observed?.listing
      ? (clubSummary(facts) ?? groupSummary(facts))
      : undefined;
  const listing =
    court?.listing ?? ordinary ?? observed?.listing ?? summary?.listing;
  const grouped =
    !court && !observed && !summary && ordinary?.splits
      ? namedGroups(facts, ordinary)
      : undefined;
  const chronological =
    ordinary && "chronological" in ordinary && ordinary.chronological;
  if (chronological) facts.ordered = chronological;
  if (grouped && listing) {
    facts.ordered = grouped.ordered;
    if (listing.chart) listing.chart = grouped.ordered;
  }
  // A projection can retain the very same subjects in storage order.
  // Bind a complete, unranked set to the requested IDs here so a table,
  // row selection and download all start on the same sample as the card.
  const namedOrder =
    "view" in r &&
    facts.subjects &&
    facts.namedSamples &&
    facts.whole &&
    facts.uniqueDrills &&
    !facts.rank &&
    !r.support;
  const order = tableOrder(
    r,
    (summary && facts.whole && !facts.rank
      ? summary.order
      : observed?.orderedGrid
    )?.map((x) => x.drill) ??
      (facts.whole &&
      field &&
      (field.joint || facts.reduction || facts.outputs?.projection)
        ? field.points.map(({ x }) => x.drill)
        : (court?.ordered && facts.whole && !facts.rank) ||
            grouped ||
            chronological ||
            (matched && !facts.rank) ||
            facts.pool ||
            facts.arranged ||
            facts.absence ||
            namedOrder
          ? facts.ordered.map((x) => x.drill)
          : undefined),
    ranking?.entry ? (row) => ranking.entry?.identify(row)?.label : undefined,
  );
  const series = seriesAnswer(facts, order);
  const league = !conflict ? leagueLine(facts) : undefined;
  const single = singleLine(facts);
  const provisional = single ? undefined : provisionalSamples(facts);
  const display = conflict ? undefined : comparisonLayout(facts);
  const comparison = facts.comparable ? display : undefined;
  const gaps = comparisons(facts, display, conflict);
  const selectedLayout = layout();
  return {
    ...facts,
    cohort,
    summary,
    tally,
    empty,
    emptyScope:
      tally?.emptyScope ??
      (empty &&
        [empty.who, empty.finding, empty.title, empty.scope, ...empty.notices]
          .filter(Boolean)
          .join(" · ")),
    zero,
    population,
    tableOrder: order,
    canTrend: facts.rows.length === 1 && (facts.rows[0].games ?? 0) > 1,
    streak,
    focus,
    ranking,
    rankExcerpt:
      ranking &&
      ranking.tied === ranking.entries.length &&
      facts.rankingBy?.cutoff &&
      facts.rankingBy.cutoff > 1 &&
      !facts.rankingBy.within.length &&
      !facts.rankingBy.focused &&
      r.group_count > 1
        ? facts.rankingBy.includeTies
          ? r.group_count
          : Math.min(facts.rankingBy.cutoff, r.group_count)
        : undefined,
    matched,
    rankedSamples,
    series,
    selected,
    inspection,
    field,
    court,
    // A fixture can pool several appearances. Date and subject keys
    // can replace GP only when one row really is one performance.
    dated: observed?.dated || court?.frame?.dated,
    onePerformance:
      (observed?.dated && !observed.mixed) ||
      (court?.frame?.dated && !court.frame.mixed),
    countLabel: observed?.countLabel ?? court?.frame?.countLabel,
    listing,
    observed,
    grouped,
    single,
    league,
    provisional,
    comparison,
    highs: comparison === "subjects" ? comparisonHighs(facts) : undefined,
    comparisonLine:
      comparison === "subjects" ? comparisonLine(facts, gaps) : undefined,
    comparisonText:
      display || facts.splitTeammate
        ? comparisonDescription(facts, display !== "subjects")
        : provisional?.description,
    winsApart: winsApart(facts, gaps),
    records: comparison ? periodLines(facts) : undefined,
    contrast: splitContrast(facts, gaps),
    splitLabels: splitLabels(facts),
    lists: gameLists(facts, comparison),
    linked,
    bounded: pair?.bounded,
    linkedHeadings: pair?.empty?.headings,
    stageLabels:
      pair?.stageLabels ??
      provisional?.source?.names ??
      clubStageLabels(facts.outputs?.series),
    matchup,
    layout: selectedLayout,
    evidenceWarning: wrongSubject
      ? "The records identify a different subject from the request. We cannot verify this result."
      : creditConflict
        ? "The reported credits disagree with the selection or supporting evidence. We cannot verify this result."
        : conflict
          ? "The reported positions and supporting evidence disagree. We cannot verify the order."
          : undefined,
    finding:
      !selectedLayout && !("view" in r) && !r.request.split_by_player
        ? planGame(r, facts)
        : undefined,
    gaps,
    relative:
      comparison === "subjects" ? relativeChanges(facts, gaps) : undefined,
  };

  function layout() {
    if (conflict) return "conflict" as const;
    if (facts.frequency) return "frequency" as const;
    if (matchup) return "matchup" as const;
    if (linked || pair?.bounded) return "linked" as const;
    if (empty) return "empty" as const;
    if (streak) return "streak" as const;
    if (selected) return "selected" as const;
    if (inspection) return "inspection" as const;
    if (series) return "series" as const;
    if (focus) return "focus" as const;
    if (matched) return "matched" as const;
    if (ranking) return "ranking" as const;
    if (field) return "field" as const;
    if (listing) return "listing" as const;
    if (league) return "league" as const;
    if (single) return "single" as const;
    if (provisional) return "provisional" as const;
    return display;
  }
}
export type Answer = ReturnType<typeof answerFor>;
