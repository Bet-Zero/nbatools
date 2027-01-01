import { catalogFraction } from "../../api/metricTerms";
import { verifiedRate } from "../../lib/quantities";
import { sampleClubs } from "../../lib/artworkEras";
import { tagged } from "../../api/notes";
import { displayNote } from "./answerNotes";
import { logSeries } from "./answerSeries";
import { dateCredit } from "../../lib/studyGameField";
import { gameContext } from "../../lib/gameContext";
import {
  fullScore,
  scoreField,
  restField,
  scoreOwner,
} from "../../lib/scoreField";
import { windowNote } from "./studyWindow";
import { recordLine, minuteRate } from "../../lib/quantities";
import { undefinedRate, missingRest, turnoverDefinition } from "./answerNotes";
import {
  countMatches,
  finalRecord,
  recordReading,
  periodRecord,
  creditLabel,
  outcomeLabel,
} from "./outcome";
import { metricLabels, type Metric } from "../../api/search";
import type { Facts } from "./answer";
import { scopeParts } from "./answerScope";
import {
  shotCounts,
  amount,
  creditText,
  basketballNumber,
  plural,
  individualEvent,
} from "../../lib/resultDisplay";
import { matchupStat } from "../../lib/search";
import { efficiency, freeThrowRate } from "../../lib/shooting";
import { outcomeRange } from "../../lib/studyDisplay";
import { lineStory, outsideFranchiseEra } from "./lineStory";
import {
  shot,
  sampleBasis,
  verifiedShots,
  sampleLine,
  supportingStats,
} from "./linePhrase";

function totalText(metric: string, value: number) {
  return creditText(
    metric,
    value,
    metric === "minutes" && !Number.isInteger(value)
      ? basketballNumber(value)
      : amount(value),
  );
}

// A one-row group, drill or leaderboard is not a direct answer. Where
// uncertainty does permit a verified subsample, keep its bounds and notes.
function directLine(a: Facts) {
  const {
    scope,
    period,
    source: r,
    rows: [sample],
    subject,
  } = a;
  if (
    a.frequency ||
    !scope ||
    !["single", "list", "frequency"].includes(a.purpose) ||
    !a.whole ||
    a.ids.length !== 1 ||
    a.rows.length !== 1 ||
    !sample.name ||
    !sample.games ||
    !Number.isSafeInteger(sample.games) ||
    sample.games < 1 ||
    sample.id !== a.ids[0] ||
    (sample.groups[subject] != null && sample.groups[subject] !== sample.id) ||
    period === "quarters" ||
    period === "halves" ||
    (scope.basis && scope.basis !== "game") ||
    !a.measures.length
  )
    return;
  const x = { ...sample, games: sample.games };
  const row = x.row;
  const observed = a.gameSamples?.observed;
  const n = x.games;
  const selection = scope.game_ids;
  if (
    selection?.length &&
    (n > selection.length ||
      new Set(selection).size !== selection.length ||
      (row.performance && !x.performance))
  )
    return;
  const clock = x.window;
  if ("view" in r) {
    if (
      !a.complete ||
      !r.complete ||
      !r.membership_complete ||
      !x.certain ||
      r.support ||
      (r.request.stages.length !== 1 && !a.opened && !a.outputs?.projection) ||
      !("kind" in scope) ||
      scope.shots ||
      r.stages.some(
        (s) =>
          !s.complete || !s.membership_complete || s.rank_complete === false,
      ) ||
      !("keys" in row) ||
      row.context.empty ||
      !row.labels[subject] ||
      row.missing.length ||
      // A group-level test qualifies this sample. It does not turn the
      // requested result into a new measure or a per-game restriction.
      a.having.some(
        (t) =>
          !Object.hasOwn(r.columns, t.column) ||
          (typeof t.value === "string"
            ? !Object.hasOwn(r.columns, t.value)
            : !Number.isFinite(t.value)),
      )
    )
      return;
    if (scope.window && !clock) return;
  } else if (
    !observed &&
    (period ? !a.gameSamples?.period : !a.gameSamples?.ordinary)
  )
    return;
  const byKey = a.measures.map((m) => m.key);
  const asRecord = a.measures[0].basis === "record" || finalRecord(byKey);
  const all = sampleLine(x, a.measures);
  if (
    all.some(
      (m) =>
        m.outcome &&
        m.basis === "count" &&
        (m.uncertain ||
          m.raw == null ||
          !Number.isSafeInteger(m.raw) ||
          m.raw < 0 ||
          m.raw > n),
    )
  )
    return;
  const per = all.find((c) => c.perMinutes)?.perMinutes;
  if (per && !x.minuteBasis) return;
  // Share a heading only when it describes the entire requested line.
  // Per-minute, per-game and total readings otherwise keep their own units.
  const scaled =
    all.length > 1 && all.every((c) => c.perMinutes === per) ? per : undefined;
  const periods = periodRecord(a, all, n);
  if (periods === false) return;
  const [c] = all;
  if (
    !observed &&
    all.some(
      (v) =>
        v.metric === "fta_rate" &&
        v.basis === "fraction" &&
        (!freeThrowRate(v.inputs, v.raw) || (v.uncertain && !v.noAttempts)),
    )
  )
    return;
  // A future native fraction uses the same proof on both routes. A
  // derived alias must not gain the corresponding catalog semantics.
  const genericRate = (v: (typeof all)[number]) =>
    v.basis === "fraction" &&
    !v.derived &&
    !v.outcome &&
    !v.quotient &&
    !shot[v.metric] &&
    v.metric !== "fta_rate" &&
    v.metric !== "win_pct" &&
    !efficiency(v.metric) &&
    catalogFraction(v.metric);
  if (
    all.some((v) => {
      const spec = genericRate(v);
      return (
        spec &&
        (v.uncertain ||
          v.denominator !== spec.denominator ||
          !verifiedRate(v.metric, v.raw, v.inputs))
      );
    })
  )
    return;
  const rate =
    c.metric === "win_pct" && c.basis === "fraction" && all.length === 1;
  const w =
    "sample" in row ? row.sample.wins : rate ? c.inputs?.[0] : row.values.wins;
  const l = "sample" in row ? row.sample.losses : row.values.losses;
  const wins =
    typeof w === "number" && Number.isSafeInteger(w) && w >= 0 && w <= n
      ? w
      : undefined;
  const record =
    x.record ?? recordLine(n, wins, typeof l === "number" ? l : undefined);
  const outcomeRecord = record?.value ?? "";
  if (asRecord && (!record || (c.basis === "record" && c.raw !== record.rate)))
    return;
  if (
    rate &&
    (wins == null ||
      c.raw !== wins / n ||
      c.inputs?.[0] !== wins ||
      c.inputs?.[1] !== n)
  )
    return;
  if (
    isDouble(c.metric) &&
    ("view" in r || !("sample" in row) || !individualEvent(r, row))
  )
    return;
  if (
    "view" in r &&
    !asRecord &&
    all.some(
      (v) =>
        (v.uncertain &&
          v.intervals !== 0 &&
          !(v.noAttempts && (shot[v.metric] || v.metric === "fta_rate"))) ||
        (!v.perMinutes &&
          !v.quotient &&
          !v.outcome &&
          !v.combination &&
          !metricLabels[v.metric as Metric] &&
          !scoreField(v.metric) &&
          !dateCredit(v.metric) &&
          v.metric !== "games") ||
        (!v.quotient &&
          ![
            "average",
            "total",
            "fraction",
            "count",
            "median",
            "deviation",
          ].includes(v.basis)) ||
        (v.basis === "fraction" &&
          !v.quotient &&
          !(
            shot[v.metric] ||
            v.metric === "fta_rate" ||
            rate ||
            (v.outcome === "win_pct" &&
              v.inputs?.[0] != null &&
              Number.isInteger(v.inputs[0]) &&
              v.inputs[0] >= 0 &&
              v.inputs[0] <= n &&
              v.inputs[1] === n &&
              v.raw === v.inputs[0] / n) ||
            efficiency(v.metric) ||
            genericRate(v)
          )) ||
        (shot[v.metric] && !v.noAttempts && !verifiedShots(v.inputs, v.raw)),
    )
  )
    return;
  if (c.metric === "games" && c.raw !== n) return;
  if (
    c.key === "primary" &&
    "sample" in row &&
    typeof row.value === "number" &&
    row.answer_value !== undefined &&
    row.answer_value !== row.value
  )
    return;
  if (
    !period &&
    !observed &&
    all.some((v) => v.outcome && v.basis === "count" && !countMatches(x, v))
  )
    return;
  const credits = observed ? all : recordReading(all, x, record, period);
  if (!credits) return;
  const recordWithRate =
    !observed &&
    credits.length === 2 &&
    credits.some((v) => v.basis === "record") &&
    credits.some((v) => v.outcome === "win_pct");
  const q = {
    ...scope,
    steps: a.steps,
    period,
    calculation: asRecord
      ? ("record" as const)
      : "calculation" in scope
        ? scope.calculation
        : undefined,
  };
  const teams =
    "team_abbrs" in row ? sampleClubs(row) : x.art.team ? [x.art.team] : [];
  return {
    a,
    x,
    columns: credits.slice(0, 3),
    credits,
    recordWithRate,
    all,
    asRecord,
    periods,
    scaled,
    wins,
    record,
    outcomeRecord,
    teams,
    q,
    observed,
    clock,
  };
}
function isDouble(metric: string) {
  return metric === "triple_double" || metric === "double_double";
}
export type DirectLine = NonNullable<ReturnType<typeof directLine>>;

export function singleLine(a: Facts) {
  const r = a.source;
  const line = directLine(a);
  if (!line) return;
  const { x, observed, columns, all, credits, asRecord, outcomeRecord } = line;
  const { row } = x;
  const [c] = columns;
  const list = a.purpose === "list";
  // The period list shows totals, with the per-appearance average in
  // its sentence. Both use the exact full-sample proof in periodSample.
  // A pooled rate has its own basis and keeps the ordinary shooting hero.
  const logTotals =
    list && a.period && "sample" in row && c.basis === "average"
      ? columns.map((v) => ({
          value: totalText(v.metric, row.sample.totals![v.metric]!),
          unit: matchupStat(v.metric),
        }))
      : undefined;
  const story = lineStory(logTotals ? { ...line, columns: [c] } : line);
  const datedLog = list && !observed ? logSeries(a) : undefined;
  const shots =
    columns.length > 1 &&
    !observed &&
    columns.every(
      (v) =>
        v.basis === "fraction" &&
        (efficiency(v.metric) ||
          (v.metric === "fta_rate" && !v.uncertain) ||
          (shot[v.metric] && verifiedShots(v.inputs, v.raw))),
    );
  const scale = line.scaled
    ? minuteRate(line.scaled).replace(/^per/, "Per")
    : undefined;
  const readings = line.periods
    ? [{ value: line.periods.value, unit: line.periods.unit, wide: true }]
    : asRecord
      ? [
          {
            value: outcomeRecord,
            unit: outcomeLabel("record", a.period)!,
            wide: outcomeRecord.length > 5,
          },
        ]
      : columns.map((v) => ({
          value:
            v.intervals === 0
              ? "No interval"
              : v.noAttempts
                ? "Undefined"
                : v.text,
          unit:
            story.frequency ??
            story.countUnit ??
            (scale
              ? matchupStat(v.metric)
              : v.metric === "games"
                ? x.games === 1
                  ? "game"
                  : "games"
                : creditLabel(v, v)),
          frequency: !!story.frequency,
          missing: v.raw == null,
          makes:
            shots && (shot[v.metric] || v.metric === "fta_rate") && v.inputs
              ? shotCounts(v.metric, amount(v.inputs[0]), amount(v.inputs[1]))
              : undefined,
        }));
  const possible =
    observed && "sample" in row
      ? columns.flatMap((v) => {
          const e = row.evidence,
            range = e?.value_ranges[v.key];
          return range && e?.uncertain_measures.includes(v.key)
            ? [
                v.label +
                  " " +
                  outcomeRange(range, v.key, v.basis === "fraction", v.metric),
              ]
            : [];
        })
      : [];
  const rest = observed && missingRest(a.steps);
  const partial = observed
    ? "Partial · Excludes " +
      plural(observed.excluded, "game") +
      " that may also qualify." +
      (rest ? " " + rest : "") +
      (possible?.length ? " Possible ranges · " + possible.join(" · ") : "")
    : undefined;
  const volume =
    story.frequency || asRecord || line.recordWithRate || shots
      ? ""
      : (columns.length === 1 && story.shots) ||
        story.overall ||
        sampleBasis(x, columns);
  // A named column need not be the scalar metric. In particular, a
  // leading GP can leave points in sample.total and APG on the card.
  const totals = "sample" in row ? row.sample.totals : undefined;
  const credit =
    totals && Object.hasOwn(totals, c.metric)
      ? totals[c.metric]
      : "sample" in row &&
          a.scope &&
          "metric" in a.scope &&
          a.scope.metric === c.metric
        ? row.sample.total
        : undefined;
  const total =
    columns.length === 1 &&
    c.basis === "average" &&
    !story.frequency &&
    !c.perMinutes &&
    gameContext(c.metric)?.additive !== false &&
    credit != null &&
    Number.isFinite(credit)
      ? totalText(c.metric, credit)
      : undefined;
  const detail = [
    !a.period &&
      !c.outcome &&
      total &&
      total +
        " " +
        (gameContext(c.metric)?.log ??
          scoreField(c.metric) ??
          matchupStat(c.metric)) +
        " total",
    !a.period &&
      !asRecord &&
      credits === all &&
      !list &&
      !a.steps.some((s) => "wl" in s) &&
      outcomeRecord &&
      outcomeRecord + " W–L",
  ]
    .filter(Boolean)
    .join(" · ");
  const periodTotal =
    total &&
    !c.outcome &&
    a.period &&
    !restField(c.metric) &&
    !fullScore(c.metric) &&
    !gameContext(c.metric) &&
    c.metric !== "abs_margin" &&
    metricLabels[c.metric as Metric]
      ? c.metric === "margin"
        ? total + " net points"
        : total +
          " " +
          (scoreField(c.metric) ??
            metricLabels[c.metric as Metric].toLowerCase()) +
          " in total"
      : undefined;
  const owner =
    !asRecord &&
    credits.length === 1 &&
    !c.derived &&
    (c.basis === "average" || c.basis === "total")
      ? scoreOwner(c.metric, a.subject === "team")
      : undefined;
  const supporting = observed ? undefined : supportingStats(credits.slice(3));
  const notices = a.notices.filter(
    (n) =>
      n !== observed?.note &&
      !(line.clock && windowNote(r, n, line.clock)) &&
      !all.some((v) => v.noAttempts && n === undefinedRate(r, v)) &&
      !(observed && tagged(r, n, "verified_values")) &&
      !(
        story.career &&
        (tagged(r, n, "career") || outsideFranchiseEra(r, n, x.dates?.[0]))
      ),
  );
  for (const n of a.notes ?? [])
    if (
      turnoverDefinition(r, n) &&
      !notices.includes(n) &&
      (a.measures.some((c) => c.metric === "tov") ||
        a.steps.some((s) => "stat" in s && s.stat === "tov"))
    )
      notices.push(n);
  return {
    x,
    // Preserve the underlying undefined reading for cells and exports.
    // On a card the interpretable quantity is the size of the sample.
    noShots:
      a.noShots && !a.period && !observed
        ? {
            value: amount(x.games!),
            unit: x.games === 1 ? "game" : "games",
            reason: a.noShots.reason,
          }
        : undefined,
    plot: story.plot,
    readings: logTotals ?? datedLog?.readings ?? readings,
    record:
      !observed && asRecord && line.record
        ? {
            value: outcomeRecord,
            rate: line.record.rate,
            unit: outcomeLabel("record", a.period)!,
          }
        : undefined,
    periodRecord: !observed ? line.periods : undefined,
    supporting,
    partial,
    dense: credits.length > 3,
    count: credits.length,
    tableTitle: c.perMinutes
      ? "Calculation"
      : asRecord
        ? "Record"
        : "Game sample",
    heading: [
      owner,
      ...(datedLog?.heading ? [datedLog.heading] : [scale, story.condition]),
    ]
      .filter(Boolean)
      .join(" · "),
    focus: datedLog || scale ? undefined : story.focus,
    lead: story.lead,
    figure: story.value,
    end: story.end,
    coverage: story.coverage,
    context: datedLog && !story.fallback ? story.fullScope : story.context,
    conditions: [
      datedLog && story.listScope,
      story.fallback || story.extra,
      c.metric === "games" &&
        c.basis === "count" &&
        a.steps.some(
          (s) => "op" in s && s.op === "or" && s.conditions.length > 1,
        ) &&
        "Each game counts once.",
    ]
      .filter(Boolean)
      .join(" · "),
    detail: logTotals
      ? c.text + " " + c.label
      : datedLog
        ? [c.text + " " + c.label, detail].filter(Boolean).join(" · ")
        : detail,
    dates:
      x.dates &&
      line.q.start_date === x.dates[0] &&
      line.q.end_date === x.dates[1] &&
      !story.limit
        ? undefined
        : story.years,
    showDates: !!story.limit && !story.observed && !list,
    notices: notices.map((n) =>
      observed && tagged(r, n, "window_unresolved")
        ? "Which games count could change."
        : displayNote(n, r),
    ),
    basis: logTotals ? undefined : volume || periodTotal,
    basisInSentence: !!scale || c.intervals === 0,
    standalone: [
      x.name,
      owner,
      ...(story.limit ? scopeParts(a, "sample") : []),
      scale,
      logTotals
        ? "Totals · " + logTotals.map((v) => v.unit).join(" · ")
        : datedLog
          ? datedLog.label
          : asRecord
            ? a.period
              ? "Final record"
              : "Record"
            : credits.length > 3
              ? plural(credits.length, "stat")
              : credits
                  .map((c) => (scale ? matchupStat(c.metric) : c.label))
                  .join(" · "),
      ...scopeParts(a, story.limit ? "season" : "all"),
      a.pregame?.text,
    ]
      .filter(Boolean)
      .join(" · "),
  };
}
