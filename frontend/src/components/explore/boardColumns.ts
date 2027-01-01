import { completePopulation } from "../../lib/collection";
import { gameContext, contextLabel } from "../../lib/gameContext";
import { scoreFieldLabel, restField } from "../../lib/scoreField";
import { shotCredit, shotMetric } from "../../lib/gameOrder";
import { verifiedRate, type Basis } from "../../lib/quantities";
import type {
  ColumnId,
  GameRequest,
  GameResult,
  ResultRow,
} from "../../api/search";
import catalog from "../../api/statLines.json";
import {
  negative,
  openField,
  perSubject,
  metricLabel,
  ratings,
  percentages,
  advanced,
  rateBasis,
  matchupStat,
} from "../../lib/search";
import { format } from "../../lib/studyDisplay";
import {
  basketballNumber,
  leadingPeer,
  peerLabels,
  ratingText,
  doubleName,
  eventUnit,
  individualEvent,
  recordFigures,
  valueText,
  creditText,
  signedText,
} from "../../lib/resultDisplay";
import {
  display,
  labels,
  families,
  titleFor,
  splitTitle,
  isFraction,
} from "./split";

export function definition(metric: string, basis: string) {
  const key = metric as GameRequest["metric"];
  const units = rateBasis[key];
  if (units)
    return units + (basis === "game" ? " · Single game" : " · Combined totals");
  return (
    (metricLabel(key) || matchupStat(metric)) +
    (basis === "game"
      ? " · Single game"
      : basis === "total"
        ? " · Total"
        : " · Per game")
  );
}

export type Column = {
  key: string;
  title: string;
  description: string;
  metric: string;
  basis: Basis;
  fraction?: boolean;
  percent?: boolean;
  get: (r: ResultRow) => number | null | undefined;
  show: (r: ResultRow) => string;
};

export function name(row: ResultRow) {
  return row.player_name || row.team_name || row.label || "All";
}

// Game lists and counts have no engine 'line'. Only additive totals from
// this exact sample may stand in for one. Never substitute visible games,
// reconstruct a ratio, or replace a missing field on a supplied line.
export function supportingAverage(r: ResultRow, metric: string) {
  if (r.line) return r.line[metric];
  const { totals, performances } = r.sample;
  const total = totals?.[metric];
  if (
    Object.hasOwn(labels, metric) &&
    !isFraction(metric) &&
    total != null &&
    performances > 0
  )
    return total / performances;
}

// The request uses points for a general game log. A named box credit
// takes the first slot, including when the log covers quarters or halves.
export function logMeasures(metric: string) {
  const order = new Set([metric, "pts", "reb", "ast"]);
  return [...order]
    .filter((key) => Object.hasOwn(labels, key) && !isFraction(key))
    .slice(0, 3);
}

// Preserve tenths for ordinary figures. If two different samples would
// look tied, increase only that label's precision in the shared column.
// Never use the formatted string to decide a rank, tie or difference.
function comparable(
  column: Column,
  rows: ResultRow[],
  within?: readonly string[],
) {
  const fraction = !!column.fraction;
  const suffix = column.percent && !fraction ? "%" : "";
  const overrides = peerLabels(
    rows,
    column.get,
    fraction,
    within?.length ? (row) => within.map((k) => row.group?.[k]) : undefined,
  );
  if (!overrides) return column;
  return {
    ...column,
    show: (row: ResultRow) => {
      const value = column.get(row);
      const specific = value != null && overrides(row, value);
      const text = (n: string) => creditText(column.metric, value!, n) + suffix;
      if (
        specific &&
        column.show(row) === text(basketballNumber(value, fraction))
      )
        return text(specific);
      return column.show(row);
    },
  };
}

export function requestedColumns(
  result: GameResult,
  samples: ResultRow[] = result.rows,
): Column[] {
  const cols = measures(result);
  const q = result.request;
  if (
    samples.length < 2 ||
    q.calculation === "record" ||
    result.drill != null ||
    openField(q, true)
  )
    return cols;
  // A long field can contain hundreds of near-neighbours. Distinguish
  // the front of a ranking without expanding the entire table.
  const peers = q.rank
    ? samples.filter((row) => leadingPeer(row, cols[0]?.key ?? "primary"))
    : samples;
  return cols.map((c, i) =>
    (q.rank && i > 0) ||
    !(
      c.percent ||
      c.fraction ||
      c.key.startsWith("avg_") ||
      (c.key === "primary" && c.basis === "average")
    )
      ? c
      : comparable(c, peers, q.analysis?.within),
  );
}

export function statColumn(k: ColumnId): Column {
  const spec = catalog[k];
  return {
    key: k,
    basis:
      spec.unit === "fraction"
        ? "fraction"
        : spec.calculation === "average"
          ? "average"
          : k.startsWith("total_")
            ? "total"
            : "count",
    title:
      k === "games"
        ? "GP"
        : k.startsWith("avg_")
          ? labels[spec.metric] || spec.unit
          : spec.unit === "fraction" || k === "wins" || k === "losses"
            ? spec.label
            : k.startsWith("total_")
              ? "Total " + matchupStat(spec.metric)
              : spec.unit,
    description:
      spec.unit === "fraction" ? definition(spec.metric, "rate") : spec.label,
    metric: k === "games" ? "games" : spec.metric,
    fraction: spec.unit === "fraction",
    get: (r) => r.values?.[k],
    show: (r) => {
      const n = r.values?.[k];
      return n == null
        ? r.missing?.includes(k)
          ? "Missing"
          : "Undefined"
        : format(n, spec.unit, spec.precision);
    },
  };
}

// A game-list request still has its own statistic. Use the server's
// exact pooled value only when the full credits prove its basis.
export function listRate(metric: string, row: ResultRow) {
  const s = row.sample;
  const credit = shotCredit(metric, (k) => s.totals?.[k]);
  return credit &&
    credit.inputs[0] === s.numerator &&
    credit.inputs[1] === s.denominator &&
    credit.raw === s.average
    ? s.average
    : undefined;
}

// A sample of games defined by a credit (for example, 30+ points)
// answers how many such games there were. A log for a different
// measure has a separate verified summary and count for each subject.
// Never summarize just the dated prefix, or mix two different bases.
function namedLogRate(result: GameResult) {
  const { request: q, rows } = result;
  const ids = q.subject === "team" ? q.team_ids : q.player_ids;
  const key = q.metric;
  const field = gameContext(key);
  const event = doubleName(key);
  const fraction =
    shotMetric(key) || !!event || !!field?.standing || key === "win_pct";
  const basis = field?.percentage
    ? "percent"
    : field?.rating
      ? "value"
      : fraction
        ? "fraction"
        : "average";
  const title = event
    ? event.charAt(0).toUpperCase() + event.slice(1) + " rate"
    : (contextLabel(key, basis) ??
      scoreFieldLabel(key, basis) ??
      (key === "win_pct" ? "Win %" : labels[key]));
  // A bare game list defaults to points, even when only another
  // threshold is specified. Keep the number of qualifying games in
  // that ambiguous case. Explicit shooting rates retain their basis.
  const definesEvent = (step: GameRequest["steps"][number]): boolean =>
    "op" in step
      ? step.conditions.some(definesEvent)
      : "stat" in step &&
        (key === "pts" ||
          (step.stat === key && (!step.owner || step.owner === "subject")));
  if (
    !result.generation ||
    !result.complete ||
    !completePopulation(result) ||
    result.has_more ||
    result.offset ||
    result.drill != null ||
    q.analysis ||
    q.rank ||
    q.limit ||
    q.matchup ||
    q.split_by_player ||
    q.sequence ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    !perSubject(q) ||
    !ids?.length ||
    ids.length !== result.group_count ||
    rows.length !== ids.length ||
    !title ||
    (q.period && !Object.hasOwn(labels, key)) ||
    (ids.length > 1 && q.steps.some(definesEvent))
  )
    return;
  const verified = (row: ResultRow) => {
    const s = row.sample,
      n = s.performances;
    if (
      !Array.isArray(row.value) ||
      !row.value.length ||
      row.answer_value != null ||
      !Number.isSafeInteger(n) ||
      n < 1 ||
      s.games !== n ||
      row.evidence?.uncertain_measures.length ||
      row.evidence?.missing?.length
    )
      return false;
    if (shotMetric(key)) return listRate(key, row) !== undefined;
    if (s.average == null || !Number.isFinite(s.average)) return false;
    if (key === "win_pct")
      return (
        s.numerator === s.wins &&
        s.denominator === n &&
        s.wins != null &&
        s.average === s.wins / n
      );
    if ((field || event || key === "minutes") && row.log_metric !== key)
      return false;
    if (field?.percentage)
      return verifiedRate(key, s.average, [s.numerator, s.denominator], true);
    if (field?.standing) return s.average >= 0 && s.average <= 1;
    if (field?.rating) return q.subject === "team";
    const total = s.totals?.[key];
    if (
      total == null ||
      (!negative.has(key) && total < 0) ||
      (event && (q.subject === "team" || total > n)) ||
      total !== s.total
    )
      return false;
    const scale = key === "minutes" ? 600 : key === "game_score" ? 10 : 1,
      ticks = Math.round(total * scale);
    return (
      Number.isSafeInteger(ticks) &&
      ticks / scale === total &&
      ticks / (scale * n) === s.average
    );
  };
  // Preserve the other player's verified value when a clock, paired
  // box or denominator is absent. Do not pivot to a difference in GP.
  if (Object.hasOwn(labels, key) && !rows.every(verified)) return;
  const get = (r: ResultRow) => (verified(r) ? r.sample.average : undefined);
  return {
    key: "primary",
    metric: key,
    basis,
    title,
    description: event
      ? "Share of games with a " + event
      : definition(
          key,
          fraction || field?.percentage || field?.rating ? "rate" : "average",
        ),
    fraction,
    percent: field?.percentage,
    get,
    show: (row) => {
      const v = get(row);
      if (v === undefined) return "Unavailable";
      if (v == null) return "—";
      if (event) return basketballNumber(v, true);
      if (field?.rating) return ratingText(key, v, true);
      const text = display(v, key);
      return ["margin", "final_margin", "rest_advantage"].includes(key)
        ? signedText(v, text)
        : creditText(key, v, text);
    },
  } satisfies Column;
}

function measures(result: GameResult): Column[] {
  const q = result.request;
  if (
    q.calculation === "games" &&
    (result.group_count > 1 || (!q.period && !Object.hasOwn(labels, q.metric)))
  ) {
    const summary = namedLogRate(result);
    if (summary) return [summary];
  }
  if (
    q.calculation === "games" &&
    result.group_count === 1 &&
    result.drill == null
  ) {
    // The API embeds at most five games. The verified totals and denominator
    // belong to the full selection, including any games still off the page.
    if (shotMetric(q.metric) && Object.hasOwn(labels, q.metric)) {
      const get = (row: ResultRow) => listRate(q.metric, row);
      return [
        {
          key: "primary",
          metric: q.metric,
          basis: "fraction",
          title: labels[q.metric],
          description: definition(q.metric, "rate"),
          fraction: true,
          get,
          show: (row) => display(get(row), q.metric),
        },
      ];
    }
    if (
      q.period &&
      !shotMetric(q.metric) &&
      result.rows.length === 1 &&
      result.rows[0].sample.totals?.[q.metric] == null
    ) {
      // Other available totals in this row are not the requested credit.
      return [
        {
          key: "primary",
          metric: q.metric,
          basis: "value",
          title: metricLabel(q.metric, q.period),
          description: metricLabel(q.metric, q.period),
          get: () => null,
          show: () => "—",
        },
      ];
    }
    const overview = logMeasures(q.metric).flatMap((metric): Column[] => {
      const get = (r: ResultRow) => supportingAverage(r, metric);
      return get(result.rows[0]) == null
        ? []
        : [
            {
              key: "avg_" + metric,
              basis: "average",
              metric,
              title: labels[metric],
              description: definition(metric, "average"),
              get,
              show: (r) => display(get(r), metric),
            },
          ];
    });
    if (overview.length) return overview;
  }
  if (q.analysis) {
    const plan = q.analysis;
    const keys = plan.measures.filter(
      (k) =>
        k !== "games" || plan.measures.length === 1 || plan.rank_by === "games",
    );
    if (plan.rank_by)
      keys.unshift(...keys.splice(keys.indexOf(plan.rank_by), 1));
    return keys.map(statColumn);
  }
  const event = eventUnit(q);
  const rate =
    !!event ||
    (["average", "rate"].includes(q.calculation) && percentages.has(q.metric));
  return [
    {
      key: "primary",
      basis:
        q.calculation === "record"
          ? "record"
          : rate
            ? advanced.has(q.metric)
              ? "percent"
              : "fraction"
            : q.calculation === "average"
              ? "average"
              : q.calculation === "total"
                ? "total"
                : ["count", "games", "wins", "losses"].includes(q.calculation)
                  ? "count"
                  : "value",
      metric: q.metric,
      title: event
        ? event
        : q.calculation === "wins" || q.calculation === "losses"
          ? titleFor(q.calculation)
          : q.calculation === "record"
            ? "W–L"
            : ratings.has(q.metric) &&
                ["rate", "average"].includes(q.calculation)
              ? metricLabel(q.metric)
              : q.calculation === "average"
                ? contextLabel(q.metric, "average", q.period) ||
                  scoreFieldLabel(q.metric, "average", q.period) ||
                  labels[q.metric] ||
                  result.unit
                : q.calculation === "total"
                  ? (restField(q.metric) &&
                      scoreFieldLabel(q.metric, "total", q.period)) ||
                    matchupStat(q.metric)
                  : result.unit,
      fraction: q.calculation === "record" || (rate && !advanced.has(q.metric)),
      percent: rate,
      description: event
        ? "Share of games with a " + doubleName(q.metric)
        : q.calculation === "wins" || q.calculation === "losses"
          ? titleFor(q.calculation) + " in the selected games"
          : q.calculation === "record"
            ? "Wins and losses in the selected games"
            : definition(q.metric, q.calculation),
      get: (r) =>
        typeof r.value === "number" && (!event || individualEvent(result, r))
          ? r.value
          : null,
      show: (r) => valueText(result, r),
    },
  ];
}

export function tableColumns(
  result: GameResult,
  selected: Column[],
  family: string,
  mine: string[],
) {
  if (family === "Compact" && result.request.calculation === "record") {
    return [
      ...selected.map((c) =>
        c.key === "primary"
          ? { ...c, show: (row: ResultRow) => recordFigures(row).line }
          : c,
      ),
      {
        key: "record_pct",
        basis: "fraction" as const,
        metric: "win_pct",
        title: "Win %",
        description: "Wins divided by games played",
        fraction: true,
        get: (row: ResultRow) =>
          typeof row.value === "number" ? row.value : null,
        show: (row: ResultRow) => recordFigures(row).percent,
      },
    ];
  }
  const preset =
    family === "Mine"
      ? mine
      : family === "Compact"
        ? result.request.analysis
          ? []
          : families.Compact
        : families[family];
  const used = new Set(
    result.request.calculation === "record"
      ? []
      : selected.map((c) => c.metric),
  );
  const extra = preset
    .filter((k) => !used.has(k) && result.rows.some((r) => r.line?.[k] != null))
    .map(
      (k): Column => ({
        key: "line_" + k,
        basis: isFraction(k) ? "fraction" : "average",
        metric: k,
        title: labels[k] || k.toUpperCase() + "/G",
        description: definition(k, "average"),
        fraction: isFraction(k),
        get: (r) => r.line?.[k],
        show: (r) =>
          creditText(k, r.line?.[k] ?? null, display(r.line?.[k], k)),
      }),
    );
  return [...selected, ...extra];
}

export function splitMeasures(
  result: GameResult,
  columns = requestedColumns(result),
) {
  const q = result.request;
  return columns.map(
    (c): Column => ({
      ...c,
      title: q.analysis
        ? titleFor(c.key as ColumnId)
        : q.calculation === "games"
          ? c.title
          : splitTitle(q) || c.title,
    }),
  );
}

// Presets affect the visible evidence, never the facts on the card.
export function splitTableColumns(
  result: GameResult,
  requested: Column[],
  family = "Compact",
  mine: string[] = [],
) {
  return tableColumns(
    result,
    requested,
    result.request.calculation === "record" ? family : "Mine",
    family === "Mine" ? mine : families[family],
  );
}

export function cardValue(r: ResultRow, c: Column) {
  return c.show(r);
}
