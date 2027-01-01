import { columnHeading } from "./answerMeasures";
import { omittedSample } from "./answerSplit";
function changeBasis(
  pair:
    | {
        now: { ref: string; games: number };
        base: { ref: string; games: number };
      }
    | undefined,
  key: string,
) {
  if (!pair) return;
  if (key === pair.now.ref || key === pair.base.ref)
    return plural(
      key === pair.now.ref ? pair.now.games : pair.base.games,
      "game",
    );
  return pair.base.games + " → " + pair.now.games + " GP";
}
import { finalResult } from "./outcome";
import { distribution } from "../../lib/studyGameField";
import ChartReader from "./ChartReader";
import {
  plotBar,
  plotDifference,
  plotMeasure,
  plottedAverage,
  plottedSample,
  seriesHeading,
  seriesFields,
  plotScope,
  resultSeries,
  sampleSummary,
  plotAvailability,
  unavailableMeasure,
  recordPlot,
} from "./answerPlot";
import { TrendLine, Histogram, ChartSample } from "./ChartViews";
import { shortDate } from "../../lib/displayDates";

import { gameLabel, gameValue } from "./logs";
import type { PlotSource } from "./useSampleEvidence";
import GamePlot from "./GamePlot";
import { useState } from "react";
import type { Answer } from "./answer";
import { scopeParts } from "./answerScope";
import { splitLabel } from "./answerSplit";
import { cardText } from "./cardText";
import CompareBars from "./CompareBars";
import { plural } from "../../lib/resultDisplay";
import "./chart.css";

function Series({
  answer: a,
  plot,
  view,
}: {
  answer: Answer;
  plot: PlotSource;
  view: string;
}) {
  const [choice, choose] = useState("");
  const [rolling, roll] = useState(false);
  const games = plot.games;
  const observed = games ?? plot.preview;
  const row = a.ordered.find((x) => x.drill === plot.drill);
  function absent(k: string) {
    const c = a.measures.find((c) => c.metric === k);
    const v = c && row?.values[c.key];
    if (
      unavailableMeasure(v) &&
      observed?.some((g) => typeof gameValue(g, k) === "number")
    )
      return;
    return plotAvailability(c, v);
  }
  const unavailable = absent(choice || a.measures[0]?.metric);
  if (!games && !unavailable)
    return (
      <ChartReader
        key={plot.key}
        collect={plot.collect}
        progress={plot.progress}
      />
    );
  const margin = resultSeries(a, games);
  const fields = seriesFields(
    a.frequency
      ? plot.fields
      : [...a.measures.map((c) => c.metric), ...plot.fields],
    (k) =>
      !!absent(k) ||
      (observed
        ? observed.some((g) => typeof gameValue(g, k) === "number")
        : plot.fields.includes(k)),
  );
  const options = margin
    ? [margin.key, ...fields.filter((k) => k !== margin.key)]
    : fields;
  const metric = options.includes(choice) ? choice : options[0];
  if (!metric) return <p>No recorded values to plot for these games.</p>;
  const { reading: v, unit } = plottedAverage(a, row, metric);
  const sample = plottedSample(a);
  const noRate = absent(metric);
  const linked = plot.file.type === "study" ? plot.file.item.link : undefined;
  const side = linked?.readings.find(
    (x) =>
      x.stat.metric === metric && x.basis !== "total" && x.basis !== "count",
  );
  const mean = linked ? side?.raw : v && !v.uncertain ? v.raw : undefined;
  const caption =
    (sample && a.single
      ? [a.single.x.name, sample.context].filter(Boolean).join(" · ")
      : undefined) ??
    ("caption" in plot.origin && !a.comparison
      ? plot.origin.caption
      : [
          (a.dimension || a.field || a.streak) && row?.name,
          a.meetings?.labels?.get(plot.drill) ?? plot.label,
          ...scopeParts(a),
        ]
          .filter(Boolean)
          .join(" · "));
  return (
    <>
      <div className="spread chartMeasure">
        <h3>
          {seriesHeading(
            metric,
            a.subject === "team",
            view,
            margin?.key === metric ? margin.title : undefined,
          )}
        </h3>
        <select
          aria-label="Chart measure"
          value={metric}
          onChange={(e) => {
            choose(e.target.value);
            roll(false);
          }}
        >
          {options.map((k) => (
            <option value={k} key={k}>
              {margin?.key === k ? margin.title : gameLabel(k)}
            </option>
          ))}
        </select>
      </div>
      <small>
        {cardText([caption, omittedSample(a)].filter(Boolean).join(" · "))}
      </small>
      {a.measures.some((c) => c.combination) && (
        <small>
          Choose a box score stat to see its game totals. The card combines the
          requested box score stats.
        </small>
      )}
      {a.measures.some((c) => c.perMinutes && c.metric === metric) && (
        <small>
          Actual game totals. The rate on the card uses the full sample’s
          minutes.
        </small>
      )}
      {noRate || !games ? (
        <p>{cardText(noRate ?? unavailable ?? "")}</p>
      ) : (
        <GamePlot
          key={JSON.stringify([view, metric, plot.key])}
          records={games}
          margin={margin?.key === metric ? margin.point : undefined}
          origin={plot.origin}
          metric={metric}
          fields={plot.fields}
          view={view}
          wantRolling={rolling}
          roll={roll}
          mean={mean}
          count={
            a.frequency ? games.length + " eligible games" : sample?.recent
          }
          unit={side?.unit ?? unit}
          displayMean={
            linked ? side?.value : !v?.uncertain ? v?.text : undefined
          }
        />
      )}
    </>
  );
}

export default function AnswerChart({
  answer: a,
  plots = [],
  inspect,
}: {
  answer: Answer;
  plots?: PlotSource[];
  inspect?: (ordinal: number) => void;
}) {
  const summary = !!(
    a.complete &&
    a.single &&
    !a.single.partial &&
    a.measures.length
  );
  const preferTrend =
    summary &&
    !!plots.length &&
    !a.measures.every(sampleSummary) &&
    !a.single?.x.values[a.measures[0].key]?.noAttempts &&
    !unavailableMeasure(a.single?.x.values[a.measures[0].key]);
  const comparable = !!(
    summary ||
    a.league ||
    a.matchup?.chart ||
    a.tally?.chart ||
    a.linked ||
    a.comparison ||
    (a.absence && !!a.rows.length) ||
    (a.presenceLogs && a.rows.length > 1) ||
    a.field ||
    a.listing?.chart ||
    a.matched?.chart ||
    a.ranking?.chart ||
    a.streak?.names
  );
  const [mode, change] = useState(
    comparable && !preferTrend
      ? "Compare"
      : preferTrend && distribution(a.measures[0].basis)
        ? "Distribution"
        : "Trend",
  );
  const [side, select] = useState(0);
  // An individual game has a W or L, not a shooting percentage.
  const series = a.linked?.fields.every((f) => finalResult(f.now.stat.metric))
    ? []
    : plots;
  const plot = series[side] ?? series[0];
  const views = [...(comparable ? ["Compare"] : []), "Trend", "Distribution"];
  return (
    <section className="subpanel chart">
      {(!!series.length || a.series) && (
        <div className="spread chartModes">
          {views.map((v) => (
            <button key={v} aria-pressed={v === mode} onClick={() => change(v)}>
              {summary && v === "Compare" ? "Summary" : v}
            </button>
          ))}
        </div>
      )}
      {a.series ? (
        <DatedPlot key={mode} series={a.series} mode={mode} inspect={inspect} />
      ) : mode === "Compare" || !plot ? (
        a.tally?.chart ? (
          <>
            <h3>{cardText(a.tally.chart.title)}</h3>
            <CompareBars title="Players" bars={a.tally.chart.points} />
            {a.tally.chart.detail && (
              <small>{cardText(a.tally.chart.detail)}</small>
            )}
          </>
        ) : a.matchup?.chart ? (
          <>
            <h3>{a.matchup.chart.axis}</h3>
            <small>
              {[a.matchup.chart.caption, a.matchup.chart.range]
                .filter(Boolean)
                .join(" · ")}
            </small>
            <CompareBars
              title={a.matchup.all ? "Share" : "Win %"}
              fraction
              bars={a.matchup.chart.points}
            />
          </>
        ) : a.linked ? (
          <>
            <h3>{cardText(a.linked.who + " · " + a.linked.heading)}</h3>
            {a.linked.relative && (
              <small>
                Relative change from {a.linked.operands[1]}
                {a.linked.note && " · " + a.linked.note}
              </small>
            )}
            {a.linked.fields.map((f) => (
              <CompareBars
                key={f.key}
                title={f.unit}
                fraction={f.gap?.rate || f.now.basis === "fraction"}
                gap={f.gap}
                directed
                relative={f.relative}
                operands={a.linked!.operands}
                bars={a.linked!.sides.map((s) => {
                  const v = s.readings.find((v) => v.key === f.key)!;
                  return {
                    label: s.label,
                    count: [
                      !s.labeledCount && s.count,
                      v.detail,
                      a.linked!.endpoints && s.dates,
                    ]
                      .filter(Boolean)
                      .join(" · "),
                    value: v.raw,
                    text: v.value,
                  };
                })}
              />
            ))}
          </>
        ) : (
          <Summary answer={a} />
        )
      ) : (
        <>
          {series.length > 1 && (
            <ChartSample
              labels={series.map((s) => s.label)}
              side={side}
              select={select}
            />
          )}
          <Series answer={a} plot={plot} view={mode} />
        </>
      )}
    </section>
  );
}
function Summary({ answer: a }: { answer: Answer }) {
  const columns = a.measures.filter((c) =>
    a.ordered.some(
      (x) =>
        !x.values[c.key].uncertain ||
        x.values[c.key].noAttempts ||
        (a.complete && unavailableMeasure(x.values[c.key])),
    ),
  );
  const [choice, choose] = useState("");
  const c = columns.find((x) => x.key === choice) ?? columns[0];
  if (!c) return <p>No verified values to plot for these samples.</p>;
  const record = recordPlot(a);
  const sample = plottedSample(a);
  if (record && a.single)
    return (
      <>
        <h3>
          {a.single.x.name} · {record.unit}
        </h3>
        <small>
          {cardText(
            [
              plotScope(a),
              a.single.periodRecord && plural(a.single.x.games, "game"),
            ]
              .filter(Boolean)
              .join(" · "),
          )}
        </small>
        <CompareBars {...record} />
      </>
    );
  const total = a.population?.ranked ?? a.source.group_count;
  const rankedField = a.field?.points.filter(
    ({ x }) => !a.population?.unranked.has(x),
  );
  const rows =
    a.listing?.chart ??
    (a.matched ?? a.ranking)?.chart?.map((p) => p.x) ??
    rankedField?.map(({ x }) => x) ??
    a.ordered;
  const names =
    a.listing?.chart?.map(
      (x) => a.listing?.splits?.names.get(x.drill) ?? x.name,
    ) ??
    (a.matched ?? a.ranking)?.chart?.map((p) => p.label) ??
    rankedField?.map(({ label }) => label) ??
    a.ordered.map(
      (x) =>
        a.streak?.names?.get(x.drill) ??
        (a.dimension ? splitLabel(a, x) : x.name),
    );
  const titles = a.ranking?.entry?.titles;
  const unavailable = a.ordered.every((x) =>
    unavailableMeasure(x.values[c.key]),
  );
  const comparisonName = c.extreme
    ? "Single-game " + c.extreme + "s · " + c.label
    : a.subject === "team"
      ? "Team comparison"
      : "Player comparison";
  const name = a.league
    ? a.league.title + " · " + c.label
    : a.matched
      ? c.key === columns[0]?.key
        ? a.matched.heading
        : c.label
      : a.pool && a.listing
        ? a.pool.who + " · " + a.listing.heading
        : a.listing
          ? c.label + " by " + (a.listing.splits?.by ?? a.subject)
          : a.streak
            ? a.streak.who + " · Streak lengths"
            : a.ranking
              ? c.key === a.rankingBy?.key
                ? a.ranking.heading
                : (titles?.get(c.key) ?? c.label) +
                  " · Ranked by " +
                  (a.rankingBy?.title ?? a.ranking.heading)
              : a.field
                ? a.field.who +
                  " · " +
                  (a.field.c.key === c.key
                    ? a.field.heading
                    : c.label +
                      " by " +
                      a.field.key +
                      (a.rank ? " · Ranked by " + a.field.c.label : ""))
                : a.single
                  ? a.single.x.name +
                    (columns.length === 1 ? " · " + c.label : "")
                  : a.dimension
                    ? a.ordered[0].name
                    : comparisonName;
  return (
    <>
      <div className="spread chartMeasure">
        <h3>
          {name}
          {unavailable && !a.single && columns.length === 1 && " · " + c.label}
        </h3>
        {columns.length > 1 && (
          <select
            value={c.key}
            aria-label="Chart measure"
            onChange={(e) => choose(e.target.value)}
          >
            {columns.map((m) => (
              <option value={m.key} key={m.key}>
                {titles?.get(m.key) ?? columnHeading(m)}
              </option>
            ))}
          </select>
        )}
      </div>
      <small>
        {cardText(a.league?.context ?? sample?.context ?? plotScope(a))}
      </small>
      {unavailable && c.rating && (
        <small>Verified possession data is missing for this sample.</small>
      )}
      {a.ranking && (
        <small>
          {cardText(
            [
              a.ranking.warning,
              rows.length < total &&
                "Showing " +
                  rows.length +
                  " of " +
                  total.toLocaleString("en-US"),
            ]
              .filter(Boolean)
              .join(" · "),
          )}
        </small>
      )}
      {a.listing && <small>{cardText(a.listing.line(rows.length))}</small>}
      {a.streak && !a.whole && (
        <small>
          Showing {rows.length} of {a.source.group_count} streaks
        </small>
      )}
      {a.field && a.field.points.length < a.source.group_count && (
        <small>
          Showing {a.field.points.length} of{" "}
          {plural(a.source.group_count, a.field.key)}
        </small>
      )}
      {a.field && a.population?.note && <small>{a.population.note}</small>}
      {a.field?.time?.detail && <small>{cardText(a.field.time.detail)}</small>}
      <CompareBars
        {...plotMeasure(c, titles?.get(c.key))}
        {...plotDifference(
          a,
          c.key,
          rows.map((x) => x.row),
          names,
        )}
        bars={rows.map((x, i) => {
          const info = a.summary?.marked(x, c.key);
          const possible = a.summary?.possible(x, c.key);
          return {
            label: a.single || a.league ? undefined : names[i],
            ...plotBar(
              c,
              x.values[c.key],
              x,
              a.observed?.volume?.(x) ??
                (a.ranking && "volume" in a.ranking
                  ? a.ranking.volume(x)
                  : a.court?.data
                    ? (a.court.data.get(x.drill)?.count ?? "")
                    : titles
                      ? ""
                      : a.outputs?.changes && "keys" in x.row
                        ? changeBasis(
                            a.outputs.changes.fields.get(x.row),
                            c.key,
                          )
                        : (a.league?.volume ?? sample?.recent)),
            ),
            ...(possible ? { text: possible, value: null } : {}),
            ...(info ? { count: info.text } : {}),
          };
        })}
      />
    </>
  );
}

// A date row has a game identity and credit, without necessarily having a
// loaded box. A point reuses its source drill rather than fetching every log.
function DatedPlot({
  series,
  mode,
  inspect,
}: {
  series: NonNullable<Answer["series"]>;
  mode: string;
  inspect?: (ordinal: number) => void;
}) {
  const [key, choose] = useState<string>(series.columns[0].key);
  const index = Math.max(
    0,
    series.columns.findIndex((f) => f.key === key),
  );
  const field = series.columns[index];
  const games = Array.from(series.credits.values(), (point) => ({
    ...point,
    ...point.cells[index],
  })).sort(
    (x, y) =>
      x.game_date.localeCompare(y.game_date) ||
      x.game_id.localeCompare(y.game_id),
  );
  const [selected, select] = useState<number>();
  const [bucket, setBucket] = useState<number[]>();
  const point = games.find((g) => g.drill === selected);
  const options =
    mode === "Trend" || !bucket
      ? games
      : games.filter((g) => bucket.includes(g.drill));
  const empty = games.filter((g) => g.raw == null).length;
  const data = {
    games,
    series: games.map((g) => g.raw),
    metric: field.metric,
  };
  return (
    <>
      <h3>
        {series.who} · {field.label} by game
      </h3>
      {series.columns.length > 1 && (
        <label className="pointPicker">
          Chart statistic
          <select
            aria-label="Chart statistic"
            value={field.key}
            onChange={(event) => {
              select(undefined);
              setBucket(undefined);
              choose(event.target.value);
            }}
          >
            {series.columns.map((f) => (
              <option key={f.key} value={f.key}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
      )}
      <small>
        {cardText(series.detail)}
        {empty > 0 && " · " + plural(empty, "game") + " without an attempt"}
      </small>
      {mode === "Trend" ? (
        <TrendLine
          {...data}
          selected={point}
          point={(i) => games[i].text + " " + field.label}
          inspect={(i) => select(games[i].drill)}
        />
      ) : (
        <Histogram
          {...data}
          selection={bucket ? options : undefined}
          pick={({ games: subset }) => {
            setBucket(subset.map((x) => x.drill));
            select(subset[0].drill);
          }}
        />
      )}
      <label className="pointPicker">
        <span>
          Game
          {point && (
            <strong>
              {point.text} {field.label}
            </strong>
          )}
        </span>
        <select
          value={selected ?? ""}
          aria-label="Select a game by date"
          onChange={(e) =>
            select(e.target.value ? Number(e.target.value) : undefined)
          }
        >
          <option value="">Choose a date</option>
          {options.map((g) => (
            <option value={g.drill} key={g.game_id}>
              {shortDate(g.game_date)} ·{" "}
              {g.raw == null ? "No attempts" : g.text + " " + field.label}
              {g.opponent ? " · " + g.opponent : ""}
            </option>
          ))}
        </select>
      </label>
      {point && inspect && (
        <button type="button" onClick={() => inspect(point.drill)}>
          View game for {shortDate(point.game_date)}
        </button>
      )}
    </>
  );
}
