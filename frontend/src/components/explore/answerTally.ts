import { summaryMark } from "./summaryMark";
import { format, bounds } from "../../lib/studyDisplay";
import { studyFields } from "./studyGames";
import { dateSpan, seasonDashes, seasonLabel } from "../../lib/displayDates";
import { scaleValue } from "../../lib/quantities";
import catalog from "../../api/statLines.json";
import type { ColumnId } from "../../api/search";
import { verifiedSubject } from "./studyPair";
import type { StudyResult, StudyRow } from "../../api/study";
import { completePopulation, isComplete } from "../../lib/collection";
import {
  periodsInOrder,
  missingPeriods,
  timeLabel,
} from "../../lib/groupDisplay";
import {
  distinctCount,
  cohort,
  cohortMetric,
  certifiedMembers,
} from "../../lib/distinctCount";
import { amount, plural } from "../../lib/resultDisplay";
import { annotation, tagged } from "../../api/notes";
import { displayNote, routineNote } from "./answerNotes";
import { memberSource } from "./studyRoster";
import type { StudyStory } from "./studyStory";

const monthName = new Intl.DateTimeFormat("en", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

// Each subject is counted once per requested period. A period can be
// omitted if no one qualifies. Never sum the periods into a season count.
export function distinctTally(r: StudyResult) {
  const count = distinctCount(r.request);
  if (!count) return;
  const members = r.view === r.request.stages[0].name;
  const drill = r.drill != null || !!r.support;
  if (
    members
      ? !count.monthly || drill
      : r.view !== r.request.stages[1].name || (drill && !count.monthly)
  )
    return;
  const period = count.monthly
    ? {
        title: members ? "Player · Month" : "Month",
        label: (row: StudyRow) =>
          [
            members && row.labels.player,
            timeLabel("month", String(row.keys.month)),
          ]
            .filter(Boolean)
            .join(" · "),
      }
    : undefined;
  const notices = r.notes.filter(
    (n) => !routineNote(n, r) && !tagged(r, n, "qualifications"),
  );
  function qualified(story: StudyStory) {
    return count?.minimum
      ? {
          ...story,
          conditions: [count.minimum, story.conditions]
            .filter(Boolean)
            .join(" · "),
        }
      : story;
  }
  const result =
    members || drill
      ? monthlyEvidence(r, count, members, notices)
      : verifiedCounts(r, count, notices);
  const title = [count.title, count.minimum].filter(Boolean).join(" · ");
  if (result) {
    const story = qualified(result.story);
    const qualifiers = drill ? playerEvidence(r, story) : undefined;
    return {
      ...count,
      period,
      ...result,
      story,
      partial: undefined,
      captionNotes: undefined,
      qualifiers,
      title: qualifiers?.standalone ?? title,
      // An exhaustive exclusion is a result, even when the summary
      // emits no rows. Keep its scope independent of the empty row set.
      emptyScope:
        "best" in result &&
        result.best === 0 &&
        r.generation &&
        !r.rows.length &&
        r.group_count === 0
          ? [
              plural(0, count.subject) + count.action + count.threshold,
              count.timeframe,
              count.minimum,
            ]
              .filter(Boolean)
              .join(" · ")
          : undefined,
    };
  }
  // A page is a useful view of a complete chronology, but cannot
  // establish its peak. An unresolved population is a different case.
  const page =
    count.monthly &&
    !members &&
    !drill &&
    !isComplete(r) &&
    completePopulation(r) &&
    r.stages.every(
      (s) =>
        s.complete && s.membership_complete && !s.additional_possible_groups,
    );
  const [row] = r.rows;
  const interval =
    !members &&
    !drill &&
    !count.monthly &&
    isComplete(r) &&
    r.rows.length === 1 &&
    countField(r, count) &&
    !Object.keys(row.keys).length &&
    countRange(row, count);
  const range = interval && interval.map(amount).join("–");
  const unresolved = notices.filter((n) => {
    const info = annotation(r, n);
    return info?.code === "unresolved_stage" && info.key === count.games.name;
  });
  const monthly =
    !members && !drill && count.monthly
      ? boundedMonths(r, count, notices, unresolved.length > 0)
      : undefined;
  // The range explains this source's risk on the card. A standalone
  // table still needs the warning, but only once if the engine supplied
  // both a marked-value note and the matching stage note.
  const covered = range || monthly ? unresolved : [];
  const partial: StudyStory =
    monthly ??
    (range
      ? {
          heading: "Possible count",
          value: range,
          unit: count.subject + "s",
          sentence: count.label + count.threshold + ".",
          coverage: "Unresolved records can change who qualifies.",
          notices,
        }
      : {
          heading: count.monthly
            ? "Players by month"
            : "Qualifying " + count.subject + "s",
          unit: page
            ? "Showing " +
              r.rows.length +
              " of " +
              plural(r.group_count, "month")
            : "Count unconfirmed",
          sentence:
            count.label +
            count.threshold +
            (count.monthly ? " in a month." : "."),
          coverage: page
            ? undefined
            : "The available records do not establish a complete count.",
          notices,
        });
  return {
    ...count,
    period,
    qualifiers: undefined,
    title,
    emptyScope: undefined,
    captionNotes:
      covered.length &&
      notices.some((n) => tagged(r, n, "marked_values")) &&
      !notices.some(
        (n) => tagged(r, n, "unresolved_stage") && !covered.includes(n),
      )
        ? covered.map((n) => displayNote(n, r))
        : undefined,
    partial: qualified({
      ...partial,
      notices: partial.notices?.filter((n) => !covered.includes(n)),
    }),
    story: undefined,
    chart: undefined,
    best: undefined,
  };
}
type Count = NonNullable<ReturnType<typeof distinctCount>>;
function population(r: StudyResult) {
  const [input, output] = r.request.stages;
  const source = r.stages.find((s) => s.name === input.name);
  const summary = r.stages.find((s) => s.name === output.name);
  if (
    !source ||
    !summary ||
    !Array.isArray(source.keys) ||
    !Array.isArray(summary.keys) ||
    // Source measurement completeness is separate from membership.
    // Older responses without an exclusion may omit the stage flags.
    ((source.excluded?.unresolved || source.complete === false) &&
      !certifiedMembers(r)) ||
    summary.complete === false ||
    !r.complete ||
    !r.membership_complete ||
    !completePopulation(r) ||
    [source, summary].some(
      (s) =>
        s.membership_complete === false ||
        s.rank_complete === false ||
        s.additional_possible_groups,
    )
  )
    return;
  return { source, summary };
}
function countField(r: StudyResult, count: Count) {
  const field = r.columns[count.key];
  return count.rowCount
    ? field?.unit === "rows" && field.dimension === "rows"
    : !field ||
        (field.unit === count.subject + "s" &&
          (field.dimension === count.key ||
            field.dimension === "distinct:" + count.subject));
}
function safeCount(row: StudyRow, count: Count) {
  const value = row.values[count.key];
  if (
    typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value >= 0 &&
    row.evidence.membership_complete === true &&
    (row.evidence.eligibility_complete === undefined ||
      row.evidence.eligibility_complete === true) &&
    !row.evidence.uncertain_measures.length &&
    !row.evidence.outcomes?.some(
      (o) => count.key in o && o[count.key] !== value,
    ) &&
    !row.evidence.value_ranges[count.key] &&
    !row.missing.length &&
    Object.keys(row.keys).join() === (count.monthly ? "month" : "")
  )
    return value;
}

function countRange(row: StudyRow, count: Count) {
  const range = row.evidence.value_ranges[count.key];
  if (
    row.values[count.key] == null &&
    row.evidence.uncertain_measures.includes(count.key) &&
    range &&
    range.length === 2 &&
    range.every(
      (v) => typeof v === "number" && Number.isSafeInteger(v) && v >= 0,
    ) &&
    Number(range[1]) > Number(range[0])
  )
    return range.map(Number);
}

// A range in a lower month does not make a provably higher month
// uncertain. Compare the entire period set, including possible ties.
function boundedMonths(
  r: StudyResult,
  count: Count,
  notices: string[],
  unresolved: boolean,
): StudyStory | undefined {
  if (
    !isComplete(r) ||
    !countField(r, count) ||
    r.additional_possible_groups ||
    r.possible_entrants?.length ||
    r.withheld?.length ||
    !r.rows.length ||
    r.rows.some((row) => Object.keys(row.keys).join() !== "month")
  )
    return;
  const periods = periodsInOrder("month", r.rows, (x) => String(x.keys.month));
  if (!periods) return;
  const values = periods.map(({ row }) => ({
    row,
    value: row.evidence.eligibility_complete
      ? safeCount(row, count)
      : undefined,
    bounds: countRange(row, count),
    label: monthName.format(new Date(row.keys.month + "-01T00:00:00Z")),
  }));
  const open = values.filter(
    ({ row }) =>
      !row.evidence.membership_complete || !row.evidence.eligibility_complete,
  );
  if (open.length) {
    // A month can disappear with its only possible qualifier. Its
    // conditional count neither erases another month nor proves a peak.
    const field = r.stages[1];
    if (
      r.complete ||
      r.membership_complete ||
      !r.columns[count.key] ||
      field?.name !== r.view ||
      field.membership_complete !== false ||
      field.groups !== r.group_count ||
      field.keys.join() !== "month" ||
      r.stages[0]?.keys.slice().sort().join() !== "month,player"
    )
      return;
    const fixed = values.flatMap(({ value, label }) =>
      value == null ? [] : [{ value, label }],
    );
    const last = fixed.at(-1);
    if (!last) return;
    const previous = fixed.at(-2);
    const unsettled = values.filter((v) => v.value == null);
    const warnings = unsettled.slice(0, 2).map(({ row, label, bounds }) => {
      const n = row.values[count.key],
        e = row.evidence;
      const conditional =
        Number.isSafeInteger(n) &&
        typeof n === "number" &&
        n > 0 &&
        !row.missing.includes(count.key) &&
        !e.value_ranges[count.key] &&
        !e.uncertain_measures.includes(count.key) &&
        !e.outcomes?.length;
      const qualifier = bounds
        ? bounds.map(amount).join("–") + " possible"
        : conditional
          ? plural(n, "player") + " provisional"
          : "count unresolved";
      return label + " · " + qualifier;
    });
    if (unsettled.length > warnings.length)
      warnings.push(
        plural(unsettled.length - warnings.length, "other unresolved month"),
      );
    return {
      heading: last.label + " · Confirmed",
      value: amount(last.value),
      unit: last.value === 1 ? "player" : "players",
      sample:
        previous &&
        previous.label +
          " · " +
          plural(previous.value, "player") +
          " confirmed",
      sentence:
        "Players qualified if they" +
        count.action +
        count.threshold +
        " that month.",
      coverage:
        warnings.join(" · ") + ". Unresolved games may change who qualifies.",
      notices: notices.filter((n) => !tagged(r, n, "changing_membership")),
    };
  }
  if (!r.membership_complete) return;
  const unsettled = values.filter((v) => v.bounds);
  if (!unsettled.length || values.some((v) => v.value == null && !v.bounds))
    return;
  const best = Math.max(...values.map((v) => v.value ?? -1));
  const highest = best >= 0 && unsettled.every((v) => v.bounds![1] < best);
  const peaks = values.filter((v) => v.value === best).map((v) => v.label);
  const ranges = unsettled
    .slice(0, 2)
    .map((v) => v.label + ": " + v.bounds!.map(amount).join("–"));
  const more = unsettled.length - ranges.length;
  return {
    heading: highest ? "Most in a month" : "Players by month",
    value: highest ? amount(best) : undefined,
    unit: highest
      ? best === 1
        ? "player"
        : "players"
      : "Some counts are provisional",
    sample: highest ? new Intl.ListFormat("en").format(peaks) : undefined,
    sentence: count.label + count.threshold + " in a month.",
    coverage:
      (unresolved
        ? "Possible counts with unresolved games · "
        : "Possible counts · ") +
      ranges.join(" · ") +
      (more ? " · " + more + " more in the table" : ""),
    notices,
  };
}

// One row per player per month in the source, one distinct count per
// month in the summary. A drill can contain hundreds of appearances and
// only a preview of its linked players. Neither is a headcount.
function monthlyEvidence(
  r: StudyResult,
  count: Count,
  members: boolean,
  notices: string[],
) {
  const pop = population(r);
  if (!pop) return;
  const { source, summary } = pop;
  if (
    source.keys.slice().sort().join() !== "month,player" ||
    summary.keys.join() !== "month" ||
    !Number.isSafeInteger(summary.groups) ||
    summary.groups < 1 ||
    !Number.isSafeInteger(source.groups) ||
    source.groups < summary.groups ||
    r.group_count !== (members ? source : summary).groups ||
    !r.rows.length
  )
    return;
  const entries = members ? r.rows : r.support?.links.map((l) => l.row);
  const month = (row: StudyRow) => String(row.keys.month);
  if (
    !entries ||
    entries.some(
      (x) => !verifiedSubject(x) || !/^\d{4}-(0[1-9]|1[0-2])$/.test(month(x)),
    ) ||
    new Set(entries.map((x) => x.keys.player + "/" + month(x))).size !==
      entries.length
  )
    return;
  const action = count.action + count.threshold;
  let story: StudyStory;
  if (members) {
    const seen = new Set(entries.map(month)).size;
    if (seen > summary.groups || (isComplete(r) && seen !== summary.groups))
      return;
    story = {
      heading: "Monthly qualifiers",
      value: amount(summary.groups),
      unit: summary.groups === 1 ? "month" : "months",
      tableTitle: "Qualifying players",
      sentence:
        (summary.groups === 1
          ? "At least one player"
          : "In each of these months, at least one player") +
        action +
        ".",
      detail:
        amount(source.groups) +
        (source.groups === 1
          ? " qualifying entry."
          : " qualifying entries in all."),
      conditions:
        summary.groups > 1
          ? "Players can qualify in more than one month."
          : undefined,
      notices,
    };
  } else {
    const [row] = r.rows,
      p = r.support,
      n = safeCount(row, count);
    if (
      !p ||
      p.scope ||
      r.drill == null ||
      r.drill < 0 ||
      r.drill >= summary.groups ||
      r.rows.length !== 1 ||
      !countField(r, count) ||
      !n ||
      n > source.groups ||
      p.linked_groups !== n ||
      entries.length > n ||
      !/^\d{4}-(0[1-9]|1[0-2])$/.test(month(row)) ||
      p.links.some(
        (l) => l.stage !== source.name || month(l.row) !== month(row),
      ) ||
      p.records.some(
        (l) =>
          l.stage !== source.name ||
          !l.game?.game_date.startsWith(month(row) + "-"),
      )
    )
      return;
    story = {
      heading: monthName.format(new Date(month(row) + "-01T00:00:00Z")),
      value: amount(n),
      unit: n === 1 ? "player" : "players",
      tableTitle: "Qualifying players’ games",
      sentence: plural(n, "player") + action + " that month.",
      notices,
    };
  }
  return {
    story,
    best: undefined,
    chart: undefined,
  };
}
// The summary describes the population. Its links preview aggregate
// lines, while the paged records are player appearances. Preserve each
// player even when two of them share a game.
function playerEvidence(r: StudyResult, story: StudyStory) {
  const [stage] = r.request.stages;
  const [row] = r.rows;
  if (stage.kind !== "games" || !r.support || !r.generation) return;
  const month = String(row.keys.month);
  const support = r.support;
  const accepts = (page: StudyResult) =>
    !!page.support &&
    page.support.count === support.count &&
    page.support.linked_groups === support.linked_groups &&
    page.support.records.length <= support.count &&
    new Set(
      page.support.records.map(
        (s) => s.game?.player_id + "/" + s.game?.game_id,
      ),
    ).size === page.support.records.length &&
    completePopulation(page) &&
    page.rows[0]?.keys === row.keys &&
    page.rows[0]?.values === row.values &&
    !page.support.scope &&
    page.support.records.every(
      ({ stage: key, game, action, rating }) =>
        key === stage.name &&
        game?.player_id &&
        game.player_name &&
        !action &&
        !rating &&
        game.game_date.startsWith(month + "-") &&
        (!stage.opponent_ids?.length ||
          stage.opponent_ids.includes(game.opponent_team_id)) &&
        !stage.steps?.some(
          (s) =>
            ("wl" in s && s.wl !== game.wl) ||
            ("venue" in s && s.venue !== game.venue),
        ),
    );
  if (!accepts(r)) return;
  const summary = (x: StudyRow) => {
    const { games, first_date: first, last_date: last } = x.values;
    const line = stage.measures.map((k) => {
      const stat = catalog[k as ColumnId],
        v = x.values[k];
      if (
        !stat ||
        typeof v !== "number" ||
        !Number.isFinite(v) ||
        x.evidence.value_ranges[k]
      )
        return;
      return (
        scaleValue(v, stat.calculation === "average" ? "average" : "total") +
        " " +
        stat.label.toLowerCase()
      );
    });
    if (typeof games !== "number" || !line.every(Boolean)) return;
    return [
      plural(games, "game"),
      ...line,
      typeof first === "string" &&
        typeof last === "string" &&
        dateSpan(first, last),
    ]
      .filter(Boolean)
      .join(" · ");
  };
  const standalone = [
    story.heading,
    story.sentence.replace(/\.$/, ""),
    seasonLabel(stage),
  ].join(" · ");
  return {
    stage,
    standalone,
    summary,
    accepts,
    fields: studyFields(stage).fields,
  };
}
function verifiedCounts(r: StudyResult, count: Count, notices: string[]) {
  const pop = population(r);
  if (
    !pop ||
    !isComplete(r) ||
    !countField(r, count) ||
    ((pop.source.excluded?.unresolved || pop.source.complete === false) &&
      (!r.columns[count.key] ||
        pop.summary.complete !== true ||
        pop.summary.membership_complete !== true ||
        !Number.isSafeInteger(pop.source.inputs) ||
        !Number.isSafeInteger(pop.source.groups) ||
        !Number.isSafeInteger(pop.summary.groups) ||
        pop.summary.additional_possible_groups === null ||
        !Number.isSafeInteger(pop.summary.inputs) ||
        pop.summary.inputs !== pop.summary.groups ||
        (pop.source.excluded?.unresolved ?? 0) > pop.source.inputs ||
        r.rows.some((x) => x.evidence.eligibility_complete !== true)))
  )
    return;
  const { source, summary } = pop;
  if (
    source.groups != null &&
    ((source.inputs != null &&
      (!Number.isSafeInteger(source.inputs) ||
        source.inputs < source.groups)) ||
      source.keys.slice().sort().join() !==
        (count.monthly ? "month,player" : count.subject) ||
      summary.keys.join() !== (count.monthly ? "month" : ""))
  )
    return;
  if (summary.groups != null && summary.groups !== r.rows.length) return;
  const totals: { month: string; value: number }[] = [];
  for (const row of r.rows) {
    const value = safeCount(row, count);
    if (value == null) return;
    totals.push({ month: String(row.keys.month ?? ""), value });
  }
  // An absent aggregate row supports a zero only when the entire
  // observed population was excluded by its statistical thresholds.
  if (!totals.length) {
    if (
      count.monthly ||
      source.groups !== 0 ||
      !(source.inputs > 0) ||
      source.excluded.calculated_filters !== source.inputs ||
      summary.inputs !== 0
    )
      return;
    totals.push({ month: "", value: 0 });
  }
  if (
    source.groups != null &&
    totals.reduce((n, x) => n + x.value, 0) !== source.groups
  )
    return;
  const periods = count.monthly
    ? periodsInOrder("month", totals, (x) => x.month)
    : undefined;
  if (count.monthly ? !periods : totals.length !== 1) return;
  const best = Math.max(...totals.map((t) => t.value));
  const months = periods
    ?.filter((p) => p.row.value === best)
    .map((p) => monthName.format(new Date(p.row.month + "-01T00:00:00Z")));
  const gap =
    periods &&
    (missingPeriods("month", periods, undefined, "").detail ||
      (periods.every((p) => p.row.value > 0)
        ? "Only months with qualifiers are shown."
        : undefined));
  const denominator =
    !count.monthly &&
    source.keys.join() === count.subject &&
    Number.isSafeInteger(source.inputs) &&
    source.inputs > 0 &&
    best <= source.inputs &&
    source.inputs === best + source.excluded.calculated_filters
      ? source.inputs
      : undefined;
  const story: StudyStory = {
    heading: count.monthly ? "Most in a month" : "",
    tableTitle: count.monthly
      ? "Players by month"
      : best
        ? count.who + " who qualified"
        : "Qualification",
    value: amount(best),
    unit: best === 1 ? count.subject : count.subject + "s",
    sample: months && new Intl.ListFormat("en").format(months),
    sourceView: count.monthly
      ? undefined
      : memberSource(r, best, count.subject),
    sentence:
      (best === 0 ? "No " + count.subject + "s" : plural(best, count.subject)) +
      count.action +
      count.threshold +
      (months
        ? months.length > 1
          ? " in each of those months."
          : " that month."
        : "."),
    detail: denominator
      ? plural(denominator, count.subject) + " in the sample."
      : undefined,
    proportion: denominator ? best / denominator : undefined,
    summary: count.threshold + (count.monthly ? " in a month" : ""),
    conditions: gap,
    notices,
  };
  return {
    story,
    best,
    chart:
      periods && periods.length > 1
        ? {
            title: seasonDashes(count.title),
            detail: [count.minimum, gap].filter(Boolean).join(" · "),
            points: periods.map(({ row, label }) => ({
              value: row.value,
              text: amount(row.value),
              count: "",
              label,
            })),
          }
        : undefined,
  };
}

// A mean across players is not a pooled per-game average. The source
// can establish who is in that mean while still bounding its value.
export function cohortFinding(r: StudyResult) {
  const c = cohort(r.request);
  if (
    !c ||
    c.monthly ||
    r.view !== c.count.name ||
    r.drill != null ||
    r.support ||
    !isComplete(r) ||
    !certifiedMembers(r) ||
    r.rows.length !== 1 ||
    r.rank_complete === false
  )
    return;
  const source = r.stages.find((t) => t.name === c.games.name),
    summary = r.stages.find((t) => t.name === c.count.name);
  const x = r.rows[0],
    e = x.evidence;
  if (
    !source ||
    source.keys?.join() !== c.subject ||
    !Number.isSafeInteger(source.groups) ||
    source.groups < 1 ||
    !summary?.membership_complete ||
    summary.keys?.length !== 0 ||
    summary.additional_possible_groups ||
    summary.groups !== 1 ||
    Object.keys(x.keys).length ||
    !e.membership_complete ||
    !e.eligibility_complete ||
    e.outcomes?.length ||
    x.context.empty
  )
    return;
  const n = source.groups;
  const values = [];
  for (const { id } of c.count.metrics) {
    const m = cohortMetric(c, id),
      col = r.columns[id];
    if (!m || m.unit !== col?.unit) return;
    const raw = x.values[id],
      range = e.value_ranges[id],
      possible = e.uncertain_measures.includes(id);
    if (m.term === undefined) {
      if (possible || range || raw !== n || x.missing.includes(id)) return;
      continue;
    }
    const bounded =
      possible && range && range.every(Number.isFinite) && range[0] < range[1];
    const missing = x.missing.includes(id);
    if (
      missing
        ? raw != null || range || possible
        : !bounded && (range || possible || !Number.isFinite(raw))
    )
      return;
    values.push({
      m,
      bounded,
      missing,
      value: missing
        ? "Unavailable"
        : bounded
          ? bounds(range, col.unit, col.precision)
          : format(raw, col.unit, col.precision),
    });
  }
  const [first] = values;
  if (!first || (!r.complete && !values.some((v) => v.bounded || v.missing)))
    return;
  const { m } = first;
  const mark = summaryMark(r, x, m.key);
  const label = plural(n, c.subject);
  const sample = label + " · " + c.threshold;
  const weighting = m.weight
    ? c.subject === "player"
      ? "Each player appearance carries equal weight."
      : "Each team game carries equal weight."
    : m.op === "mean"
      ? "Each " + c.subject + " carries equal weight."
      : undefined;
  const qualified =
    n === 1
      ? "The " + c.subject + " qualifies."
      : (n === 2 ? "Both " + c.subject + "s" : "All " + label) + " qualify.";
  const heading = first.bounded ? "Possible " + m.term.toLowerCase() : m.term;
  const description =
    m.op === "sd"
      ? "Variation across " +
        c.subject +
        "s, measured by the standard deviation."
      : m.op === "median"
        ? "The middle value among the qualifying " + c.subject + "s."
        : undefined;
  const story: StudyStory = {
    heading,
    unit: first.missing ? m.name + " unavailable" : m.name,
    value: first.missing ? undefined : first.value,
    tableTitle: "Across " + label,
    sample,
    sentence: [
      mark?.text ??
        weighting ??
        description ??
        (m.op === "sum"
          ? "Combined across all " + label + "."
          : "The " +
            (m.op === "max" ? "highest" : "lowest") +
            " " +
            m.name.toLowerCase() +
            " among the " +
            label +
            " was " +
            first.value +
            "."),
      ...values.slice(1, 3).map(({ m, value }) => m.label + " " + value + "."),
    ].join(" "),
    coverage: values.some((v) => v.missing)
      ? qualified + " Missing records prevent a complete calculation."
      : values.some((v) => v.bounded)
        ? qualified +
          " The figures can change as unresolved records are settled."
        : undefined,
    sourceView: memberSource(r, n, c.subject),
    notices: r.notes
      .filter(
        (t) =>
          !routineNote(t, r) &&
          !tagged(
            r,
            t,
            "marked_values",
            "qualifications",
            "excluded_support",
            "unresolved_stage",
            "missing_values",
          ),
      )
      .map((t) => displayNote(t, r)),
  };
  return {
    story,
    title: [m.label, mark?.text, c.timeframe, sample, weighting]
      .filter(Boolean)
      .join(" · "),
  };
}
