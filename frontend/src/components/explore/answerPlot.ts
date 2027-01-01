import { omittedSample } from "./answerSplit";
import { dateCredit } from "../../lib/studyGameField";
import { gameContext } from "../../lib/gameContext";
import { scoreField, restField } from "../../lib/scoreField";
import { isFraction, labels } from "./split";
import { metricLabel } from "../../lib/search";
import { gameLabel } from "./logs";
import { freeThrowRate } from "../../lib/shooting";
import type { Game, Metric } from "../../api/search";
import { periodResult, finalResult } from "./outcome";
import { basketballNumber, plural } from "../../lib/resultDisplay";
import {
  columnHeading,
  periodLabel,
  displaySample,
  type Measure,
  type Reading,
} from "./answerMeasures";
import type { Answer, Sample } from "./answer";
import type { SampleRow } from "./logs";
import { readingAttempts } from "./linePhrase";
import { scopeParts } from "./answerScope";

// A record or count is a result over a sample. Its first chart view
// should not silently substitute a qualifying box field for that answer.
export function sampleSummary(c: Measure) {
  return (
    !!c.outcome ||
    c.metric === "games" ||
    c.metric === "double_double" ||
    c.metric === "triple_double" ||
    c.basis === "record"
  );
}

// Plot only the difference already established for this exact population.
// Some splits carry a third, neutral sample outside the two operands. A
// cropped set, repeated row or optional context cannot inherit that gap.
export function plotDifference(
  a: Answer,
  key: string | undefined,
  rows: readonly Sample["row"][],
  labels: readonly string[],
) {
  const gap = key && a.gaps.get(key);
  if (
    !gap ||
    a.operands.length !== 2 ||
    rows.length !== a.ordered.length ||
    labels.length !== rows.length ||
    !a.ordered.every((x) => rows.includes(x.row))
  )
    return;
  const operands = a.operands.map((x) => labels[rows.indexOf(x.row)]);
  if (!operands.every(Boolean)) return;
  return {
    gap,
    operands,
    directed: a.purpose === "difference",
    presence: a.dimension === "presence",
  };
}

export function plotMeasure(c: Measure, title?: string) {
  return {
    title: c.basis === "record" ? "Win %" : (title ?? columnHeading(c)),
    quantity: c.extreme ? c.label : undefined,
    relativeAxis: c.basis === "relative",
    fraction: c.basis === "record" || c.basis === "fraction",
    percent: c.basis === "percent",
  };
}

// A complete result may legitimately lack the requested statistic.
// A missing reading still owns its label and its place in the selector.
// Never chart an interval or an uncertain point as a final value.
export function unavailableMeasure(v?: Reading) {
  return !!v && v.raw == null && !v.range && !v.noAttempts && v.intervals !== 0;
}
export function plotAvailability(c?: Measure, v?: Reading) {
  if (!c || !v) return;
  if (unavailableMeasure(v))
    return (
      c.label +
      " is unavailable" +
      (c.rating ? " without verified possession data." : " for this sample.")
    );
  return missingRate(c, v);
}

// An observed zero denominator still answers the request. Keep it in
// the selector and identify its inputs without plotting it at zero.
function rateVolume(c: Measure, v: Reading) {
  if (c.metric === "fta_rate" && (!v.uncertain || v.noAttempts))
    return freeThrowRate(v.inputs, v.raw);
  if (v.noAttempts)
    return c.metric === "ts_pct"
      ? "0 FGA · 0 FTA"
      : c.metric === "efg_pct"
        ? "0 FGA"
        : v.inputs?.join("/");
  return readingAttempts(v, c);
}
function missingRate(c?: Measure, v?: Reading) {
  if (!c || !v?.noAttempts) return;
  return [c.label + " is undefined", v.noAttempts, rateVolume(c, v)]
    .filter(Boolean)
    .join(" · ");
}

// The chart doesn't own the arithmetic or the precision. Suppress
// unavailable bars, not the label explaining why they are missing.
export function plotBar(
  c: Measure,
  v: Reading,
  sample: string | Pick<Sample, "games" | "minuteBasis" | "record">,
  caption?: string,
) {
  const { raw, text, uncertain, noAttempts } = v;
  const count =
    typeof sample === "string"
      ? sample
      : sample.games == null
        ? undefined
        : plural(sample.games, "game");
  const basis =
    c.perMinutes && typeof sample !== "string"
      ? sample.minuteBasis
      : v.intervals != null
        ? plural(v.intervals, "interval")
        : rateVolume(c, v);
  return {
    count:
      c.metric === "games"
        ? ""
        : (v.trials ?? [caption ?? count, basis].filter(Boolean).join(" · ")),
    value: uncertain ? null : raw,
    text:
      (v.intervals === 0 ? "No interval" : undefined) ??
      noAttempts ??
      (uncertain
        ? "Unavailable"
        : c.basis === "record"
          ? text + " · " + basketballNumber(raw!, true)
          : c.outcome === "win_pct" &&
              typeof sample !== "string" &&
              sample.record &&
              sample.record.rate === raw
            ? sample.record.value + " · " + text
            : text),
  };
}

export function plottedSample(a?: Answer) {
  if (!a?.single || a.single.partial) return;
  return a.single.plot ?? { context: plotScope(a), recent: undefined };
}
// Keep the requested side in front of optional box credits. A team
// score isn't an extra player statistic or a field to add to every query.
export function seriesFields(
  preferred: string[],
  available: (k: string) => boolean,
) {
  return [...new Set([...preferred, ...Object.keys(labels)])].filter(
    (k) =>
      (Object.hasOwn(labels, k) ||
        scoreField(k) ||
        gameContext(k) ||
        dateCredit(k)) &&
      available(k),
  );
}
export function seriesTitle(metric: string, team: boolean) {
  const date = dateCredit(metric);
  if (date) return date.title;
  const context = gameContext(metric);
  if (context)
    return context.standing || context.rank
      ? "Team " + context.title.toLowerCase()
      : context.title;
  if (restField(metric))
    return metric === "rest"
      ? "Team rest days"
      : "Team rest minus opponent rest";
  if (metric === "abs_margin") return "Score gap";
  if (metric === "final_abs_margin") return "Final score gap";
  if (metric === "final_margin") return "Final scoring margin";
  if (metric === "game_pts")
    return team ? "Full-game team points" : "Full-game points";
  if (metric === "final_team_pts") return "Full-game team points";
  if (metric === "final_opp_pts") return "Full-game points allowed";
  if (scoreField(metric))
    return metric === "opp_pts"
      ? "Points allowed"
      : metric === "team_pts"
        ? "Team points"
        : metric === "margin"
          ? "Scoring margin"
          : "Both teams’ points";
  const field = metricLabel(metric as Metric) || gameLabel(metric);
  return team
    ? "Team " +
        field.replace(/^[A-Z](?=[a-z])/, (letter) => letter.toLowerCase())
    : field;
}
export function seriesHeading(
  metric: string,
  team: boolean,
  view: string,
  margin?: string,
) {
  if (metric === "gap" && !margin)
    return view === "Trend"
      ? "Days since previous selected game"
      : "Distribution of gaps in days";
  return (
    (margin ?? seriesTitle(metric, team)) +
    (view === "Trend" ? " by game" : " distribution")
  );
}
// A plotted reference line describes the sample average or pooled rate,
// even when the hero is a total or a minutes-normalized number.
export function plottedAverage(
  a: Answer | undefined,
  x: Sample | undefined,
  metric: string,
) {
  // A frequency describes how many games passed a test. It cannot
  // stand in for the mean of the credit tested in those games.
  const measure = a?.frequency
    ? undefined
    : a?.measures.find(
        (c) =>
          c.metric === metric &&
          !c.perMinutes &&
          (c.basis === "average" ||
            c.basis === "fraction" ||
            c.basis === "percent" ||
            c.rating ||
            (c.basis === "value" && gameContext(metric)?.rating)),
      );
  const v = measure && x?.values[measure.key];
  return {
    measure,
    reading: v,
    unit:
      measure?.label ??
      (a?.period && !isFraction(metric)
        ? periodLabel(metric, a.period)
        : undefined),
  };
}
export function plotScope(a: Answer) {
  if (a.matched)
    return [a.matched.condition, a.matched.context].filter(Boolean).join(" · ");
  if (
    a.ranking &&
    (a.outputs?.changes ||
      a.report ||
      (a.ranking.entry &&
        (a.rankingBy?.within.length ||
          ("clock" in a.ranking.entry && a.ranking.entry.clock))))
  )
    return a.ranking.context;
  if (a.ranking && a.purpose === "streak")
    return [a.ranking.condition, a.ranking.context].filter(Boolean).join(" · ");
  if ((a.pool || a.court || a.summary || a.observed || a.report) && a.listing) {
    return [
      a.observed?.who,
      a.observed?.peer,
      ...a.listing.scope,
      omittedSample(a),
    ]
      .filter(Boolean)
      .join(" · ");
  }
  // The card can shorten its sentence when a role is already in the
  // headline. The chart always needs the full filters and the same field.
  const scope = a.field?.scope ?? scopeParts(a).join(" · ");
  const rank =
    a.ranking && "field" in a.ranking
      ? a.ranking.tableCutoff
      : !a.field && a.rankingBy?.limit;
  return [scope, rank, omittedSample(a)].filter(Boolean).join(" · ");
}

// The game table includes extra per-game columns and can attach a separate
// optional reference sample. Neither may change a requested comparison.
export function gamePlotMeasures(rows: SampleRow[], a: Answer) {
  return a.credits.flatMap((c) => {
    const read = (item: SampleRow) => displaySample(a, item.row)?.values[c.key];
    return rows.some((row) => {
      const v = read(row);
      return (
        v?.raw != null || v?.noAttempts || (a.complete && unavailableMeasure(v))
      );
    })
      ? [{ ...c, read }]
      : [];
  });
}

// A games response carries the final record as one credit. A study sends
// the two exhaustive counts. Both were checked against GP by singleLine.
// Period records include ties, so they have no implicit binary win rate.
export function recordPlot(a?: Answer) {
  const line = a?.single;
  if (!a?.complete || !line || line.partial) return;
  if (line.record) {
    const { rate, value, unit } = line.record;
    return {
      unit,
      title: a.period ? "Final win %" : "Win %",
      fraction: true,
      bars: [
        {
          value: rate,
          text: value + " · " + basketballNumber(rate, true),
          count: plural(line.x.games, "game"),
        },
      ],
    };
  }
  if (line.periodRecord) {
    const { w, l, t, unit } = line.periodRecord;
    return {
      unit,
      title: "Games",
      fraction: false,
      bars: [w, l, t].map((v, i) => ({
        label: ["Wins", "Losses", "Ties"][i],
        count: "",
        text: String(v),
        value: v,
      })),
    };
  }
}

// Prefer a score margin to an unrelated default points series. Do not
// substitute the player's plus-minus or a quarter score for the final.
export function resultSeries(a?: Answer, games?: Game[]) {
  if (!a || !games?.length || !a.measures.length) return;
  const period =
    a.period && a.measures.every((c) => !!c.outcome && periodResult(c.outcome));
  const final = a.measures.every((c) => !!c.outcome && finalResult(c.outcome));
  if (!period && !final) return;
  const prefix = final && a.period ? "final_" : "";
  const key = prefix + "margin";
  if (
    !games.every((g) => {
      const stats = g.stats;
      if (!stats || (a.period ? stats.period !== a.period : stats.period))
        return false;
      const own = stats[prefix + "team_pts"],
        other = stats[prefix + "opp_pts"];
      return (
        typeof own === "number" &&
        Number.isSafeInteger(own) &&
        own >= 0 &&
        typeof other === "number" &&
        Number.isSafeInteger(other) &&
        other >= 0 &&
        stats[key] === own - other &&
        (period || (own !== other && (own > other ? "W" : "L") === g.wl))
      );
    })
  )
    return;
  const where = period ? " " + a.period : "";
  return {
    key,
    title: (period ? a.period : "Final") + " margin",
    point: (value: number) =>
      !value
        ? "Tied" + where
        : (value > 0 ? "Won" : "Lost") + where + " by " + Math.abs(value),
  };
}
