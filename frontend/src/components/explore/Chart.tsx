import { columnHeading } from "./answerMeasures";
import { seasonDashes } from "../../lib/displayDates";
import { ChartSample } from "./ChartViews";
import { displaySample } from "./answerMeasures";
import { contextLabel } from "../../lib/gameContext";
import { scoreField } from "../../lib/scoreField";
import ChartReader from "./ChartReader";
import { plural } from "../../lib/resultDisplay";
import type { Answer } from "./answer";
import CompareBars from "./CompareBars";
import type { SplitPlan } from "./presentation";
import LogProgress from "./LogProgress";
import type { GameLogs } from "./useGameLogs";
import { useState } from "react";

import { describeScope } from "../../lib/search";
import { cardText } from "./cardText";
import { gameScope, sampleParts } from "./gameScope";
import { singleSample } from "./singleSample";

import { gameLabel, gameValue, logMetric, type SampleRow } from "./logs";
import {
  display,
  isFraction,
  labels,
  sampleCount,
  splitOutcome,
} from "./split";

import Icon from "./Icon";
import "./chart.css";
import { supportingAverage } from "./boardColumns";
import {
  plotAvailability,
  unavailableMeasure,
  sampleSummary,
  resultSeries,
  recordPlot,
  gamePlotMeasures,
  plotBar,
  plotDifference,
  plotMeasure,
  plottedAverage,
  plottedSample,
  seriesHeading,
  seriesFields,
  plotScope,
} from "./answerPlot";
import GamePlot from "./GamePlot";

// Each bar already names its sample and game count. Two players can
// play in the same game, so their appearances are never a shared GP.
function chartScope({ result }: SampleRow, plan?: SplitPlan) {
  if (plan)
    return {
      context: [plan.competition, plan.constraints, plan.missing]
        .filter(Boolean)
        .join(" · "),
    };
  const { game_ids, ...q } = result.request;
  // Win and venue belong next to the count unless a window makes order
  // significant. Preserve the ordered description for any complex sample.
  const window =
    singleSample(result) &&
    q.steps.some((s) => "last" in s) &&
    gameScope(result);
  const simple = !q.period && sampleParts(q.steps, result);
  const scope = seasonDashes(
    describeScope(
      window
        ? { ...q, steps: [], opponent_ids: undefined, team_ids: undefined }
        : simple
          ? { ...q, steps: [] }
          : q,
      result.identities,
      true,
      false,
      "game",
    ),
  );
  const recent =
    window && window.limit
      ? [
          window.leadIn?.replace(/, $/, "") ||
            (!window.filtered &&
              result.rows[0].sample.performances < window.limit &&
              "Up to " + plural(window.limit, "qualifying game")),
          window.games.replace(/^(his|their) last /, "Last "),
        ]
          .filter(Boolean)
          .join(" · ")
      : undefined;
  return {
    recent,
    context: [
      q.end_season && q.end_season !== q.season && "NBA coverage",
      scope,
      simple && simple.suffix,
      game_ids?.length && plural(game_ids.length, "selected game"),
    ]
      .filter(Boolean)
      .join(" · "),
  };
}

type ChartProps = {
  rows: SampleRow[];
  source: GameLogs;
  refresh: () => void;
  reveal?: (row: SampleRow, button: HTMLButtonElement) => void;
} & ({ plan: SplitPlan; answer?: never } | { plan?: never; answer: Answer });
export default function Chart(props: ChartProps) {
  const { rows, plan, source, refresh, reveal } = props;
  const answer = props.plan ? props.plan.answer : props.answer;
  const first = logMetric(rows[0].result);
  const q = rows[0].result.request;
  // A total and a per-game value can refer to the very same box field.
  // Compare the requested columns. Trends still use individual games.
  const requested = gamePlotMeasures(rows, answer);
  const keyOf = (c: (typeof requested)[number]) => {
    if (c.key === "games" || c.key === "wins" || c.key === "losses")
      return c.key;
    if (!q.analysis && (q.calculation === "wins" || q.calculation === "losses"))
      return q.calculation;
    if (!q.analysis && q.calculation === "count") return "games";
    if (c.basis === "record") return "win_pct";
    return c.basis === "total" ? "total_" + c.metric : c.metric;
  };
  const single = (!plan || !!plan.initial) && rows.length === 1;
  const average = (x: SampleRow, k: string) =>
    single && q.calculation === "games" && k === q.metric && isFraction(k)
      ? requested.find((c) => c.metric === k)?.read(x)?.raw
      : single
        ? supportingAverage(x.row, k)
        : x.row.line?.[k];
  const unavailable = (key: string, x: SampleRow) => {
    const c = requested.find((c) => c.metric === key);
    const v = c?.read(x);
    if (
      unavailableMeasure(v) &&
      source.logs[x.key ?? x.label]?.games?.some(
        (g) => typeof gameValue(g, key) === "number",
      )
    )
      return;
    return plotAvailability(c, v);
  };
  const keys = seriesFields(
    [first, ...requested.map((c) => c.metric), "pts", "reb", "ast"],
    (k) =>
      requested.some(
        (c) =>
          c.metric === k &&
          (contextLabel(k, c.basis) ||
            (scoreField(k) && (c.basis === "average" || c.basis === "total"))),
      ) || rows.some((x) => average(x, k) != null || unavailable(k, x)),
  );
  const record = single ? recordPlot(answer) : undefined;
  const combined = !!record && requested.length > 1;
  const choices = new Map(requested.map((c) => [keyOf(c), c]));
  const options = [
    ...new Set([
      ...(combined ? ["record"] : []),
      ...choices.keys(),
      ...keys.filter((k) => Object.hasOwn(labels, k)),
    ]),
  ];
  const outcomeOnly = requested.length > 0 && requested.every(sampleSummary);
  const [view, set] = useState(
      single &&
        keys.length &&
        !outcomeOnly &&
        !requested[0]?.read(rows[0])?.noAttempts &&
        !unavailableMeasure(requested[0]?.read(rows[0]))
        ? "Trend"
        : "Compare",
    ),
    [side, select] = useState(0),
    [choice, measure] = useState(options[0] ?? first);
  const [wantRolling, roll] = useState(false);
  if (!options.length)
    return <p>No verified chart measures for this sample.</p>;
  const column = choices.get(choice);
  const item = rows[side],
    log = source.logs[item.key ?? item.label];
  const margin = resultSeries(answer, log?.games);
  const trends = margin ? [margin.key, ...keys] : keys;
  const metric =
    view === "Compare"
      ? (column?.metric ?? choice)
      : (trends.find(
          (key) =>
            key === (choice === "games" ? first : (column?.metric ?? choice)),
        ) ??
        trends[0] ??
        first);
  const absent = unavailable(metric, item);
  const missing =
    column && rows.every((row) => unavailableMeasure(column.read(row)));
  const rate = isFraction(metric);
  const scale = column
    ? plotMeasure(column)
    : { title: labels[metric], fraction: rate };
  const sampleLabel = (s: SampleRow) => plan?.label(s) ?? s.label;
  function switchView(next: string) {
    set(next);
    if (next === "Compare" && !options.includes(choice)) measure(options[0]);
  }
  const { reading, unit } = plottedAverage(
    answer,
    displaySample(answer, item.row),
    metric,
  );
  const label =
    view !== "Compare"
      ? seriesHeading(
          metric,
          q.subject === "team",
          view,
          margin?.key === metric ? margin.title : undefined,
        )
      : plan
        ? plan.player || "Split comparison"
        : single
          ? item.label
          : column?.extreme
            ? "Single-game " + column.extreme + "s · " + column.label
            : q.subject === "team"
              ? "Team comparison"
              : "Player comparison";
  const outcome = splitOutcome(item.result.request);
  const scope = (single && plottedSample(answer)) || chartScope(item, plan);
  const headToHead = rows.length === 2 && !!answer.meetings;
  const context = [
    view !== "Compare" &&
      (plan
        ? plan.player
        : headToHead
          ? (answer.meetings?.labels?.get(item.drill ?? -1) ??
            rows.map((r) => r.label).join(" vs "))
          : single && item.label),
    (answer.comparison || answer.subset) && answer.dimension !== "presence"
      ? plotScope(answer)
      : scope.context,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <section className="subpanel chart">
      <div className="spread chartModes">
        {["Compare", "Trend", "Distribution"].map((k) => (
          <button
            key={k}
            disabled={k !== "Compare" && !keys.length}
            aria-pressed={k === view}
            onClick={() => switchView(k)}
          >
            {k === "Compare" && rows.length === 1 ? "Summary" : k}
          </button>
        ))}
      </div>
      <div className="spread chartMeasure">
        <h3>{label}</h3>
        <select
          aria-label="Chart measure"
          value={view === "Compare" ? choice : metric}
          onChange={(e) => {
            measure(e.target.value);

            roll(false);
          }}
        >
          {(view === "Compare" ? options : trends).map((k) => (
            <option key={k} value={k}>
              {view === "Compare"
                ? k === "record"
                  ? record?.unit
                  : choices.has(k)
                    ? columnHeading(choices.get(k)!)
                    : labels[k]
                : margin?.key === k
                  ? margin.title
                  : gameLabel(k)}
            </option>
          ))}
        </select>
      </div>
      <small>{cardText(context)}</small>
      {view === "Compare" && missing && column?.rating && (
        <small>Verified possession data is missing for this sample.</small>
      )}
      {view === "Compare" ? (
        <>
          {record && (choice === "record" || column?.basis === "record") ? (
            <CompareBars
              {...record}
              bars={record.bars.map((b) => ({
                ...b,
                count: scope.recent ?? b.count,
                reveal: reveal ? (button) => reveal(item, button) : undefined,
              }))}
            />
          ) : (
            <CompareBars
              {...scale}
              {...plotDifference(
                answer,
                column?.key,
                rows.map((x) => x.row),
                rows.map(sampleLabel),
              )}
              bars={rows.map((x) => {
                const reading = column?.read(x);
                const count =
                  scope.recent ??
                  sampleCount(x.row.sample.performances, outcome);
                const value = column ? null : average(x, metric);
                return {
                  label: !single ? sampleLabel(x) : undefined,
                  ...(column && reading
                    ? plotBar(column, reading, count)
                    : { value, count, text: display(value, metric) }),
                  reveal: reveal ? (button) => reveal(x, button) : undefined,
                };
              })}
            />
          )}
          <div className="spread chartFoot">
            {reveal && (
              <small>
                {absent
                  ? "Choose a sample to see games."
                  : "Select a bar to go to its game log."}
              </small>
            )}
            {keys.length > 0 && (
              <button type="button" onClick={() => switchView("Trend")}>
                See trend <Icon name="submit" size={15} />
              </button>
            )}
          </div>
        </>
      ) : (
        <>
          {rows.length > 1 && (
            <ChartSample
              labels={rows.map(sampleLabel)}
              side={side}
              select={select}
            />
          )}
          {absent ? (
            <p>{cardText(absent)}</p>
          ) : !log?.games ? (
            <ChartReader
              key={item.key ?? item.label}
              collect={() => source.collect(item)}
              progress={(stop, resume) => (
                <LogProgress
                  item={item}
                  source={source}
                  refresh={refresh}
                  stop={stop}
                  resume={resume}
                />
              )}
            />
          ) : (
            <GamePlot
              key={JSON.stringify([view, metric, side])}
              records={log.games}
              margin={margin?.key === metric ? margin.point : undefined}
              view={view}
              metric={metric}
              fields={source.columns}
              origin={item.result}
              count={scope.recent ?? sampleCount(log.games.length, outcome)}
              mean={
                reading
                  ? reading.uncertain
                    ? undefined
                    : reading.raw
                  : average(item, metric)
              }
              displayMean={reading?.text}
              unit={unit}
              wantRolling={wantRolling}
              roll={roll}
            />
          )}
        </>
      )}
    </section>
  );
}
