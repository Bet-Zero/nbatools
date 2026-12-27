import type { SplitPlan } from "./presentation";
import LogProgress from "./LogProgress";
import type { GameLogs } from "./useGameLogs";
import { useState } from "react";
import type { Game, Metric } from "../../api/search";
import { plural } from "../../lib/resultDisplay";
import { seasonSpan, metricLabel } from "../../lib/search";
import { gameValue, gameLabel, logMetric, type SampleRow } from "./logs";
import {
  display,
  isFraction,
  labels,
  sampleCount,
  splitOutcome,
} from "./split";
import { Histogram, TrendLine } from "./ChartViews";
import Icon from "./Icon";
import "./chart.css";
import {
  splitColumns,
  supportingAverage,
  gap,
  statColumn,
} from "./boardColumns";
import { GameLog } from "./Games";

export default function Chart({
  rows,
  plan,
  source,
  refresh,
  reveal,
}: {
  rows: SampleRow[];
  plan?: SplitPlan;
  source: GameLogs;
  refresh: () => void;
  reveal?: (row: SampleRow) => void;
}) {
  const load = (sample: SampleRow) => source.expand(sample, false, true);
  const first = logMetric(rows[0].result);
  const q = rows[0].result.request;
  // A total and a per-game value can refer to the very same box field.
  // Compare the requested columns. Trends still use individual games.
  const requested = (
    plan?.requested ?? splitColumns(rows[0].result, "Compact", []).requested
  ).filter((c) => rows.some((s) => c.get(s.row) != null));
  // GP is already beside the name in a table. Here an explicit Games
  // selection needs a separate option from each of the requested totals.
  if (
    !plan &&
    q.analysis?.measures.includes("games") &&
    !requested.some((c) => c.key === "games")
  ) {
    requested.push({ ...statColumn("games"), title: "Games" });
  }
  const keyOf = (c: (typeof requested)[number]) => {
    if (c.key === "games" || c.key === "wins" || c.key === "losses")
      return c.key;
    if (!q.analysis && q.calculation === "count") return "games";
    if (c.title === "W–L") return "win_pct";
    return c.title.startsWith("Total ") || c.key.startsWith("total_")
      ? "total_" + c.metric
      : c.metric;
  };
  const single = !plan && rows.length === 1;
  const average = (x: SampleRow, k: string) =>
    single ? supportingAverage(x.row, k) : x.row.line?.[k];
  const keys = [
    ...new Set([
      first,
      ...requested.map((c) => c.metric),
      "pts",
      "reb",
      "ast",
      ...Object.keys(labels),
    ]),
  ].filter((k) => labels[k] && rows.some((x) => average(x, k) != null));
  const options = [...new Set([...requested.map(keyOf), ...keys])];
  const outcomeOnly =
    requested.length > 0 &&
    requested.every(
      (c) =>
        c.metric === "win_pct" ||
        c.metric === "double_double" ||
        c.metric === "triple_double" ||
        c.key === "games" ||
        c.title === "W–L",
    );
  const [view, set] = useState(
      single && keys.length && !outcomeOnly ? "Trend" : "Compare",
    ),
    [side, select] = useState(0),
    [choice, measure] = useState(options[0] ?? first);
  const [wantRolling, roll] = useState(false),
    [selection, pick] = useState<{ games: Game[]; label: string }>();
  if (!options.length)
    return <p>No verified chart measures for this sample.</p>;
  const column = requested.find((c) => keyOf(c) === choice);
  const metric =
    view === "Compare"
      ? (column?.metric ?? choice)
      : (keys.find(
          (key) =>
            key === (choice === "games" ? first : (column?.metric ?? choice)),
        ) ??
        keys[0] ??
        first);
  const item = rows[side],
    log = source.logs[item.key ?? item.label];
  const games = [...(log?.games || [])].sort(
    (a, b) =>
      a.game_date.localeCompare(b.game_date) ||
      a.game_id.localeCompare(b.game_id),
  );
  const rollingKey = "rolling5_" + metric;
  const canRoll =
    games.length >= 5 &&
    games.some((g) => g.stats && Object.hasOwn(g.stats, rollingKey));
  const rolling = wantRolling && view === "Trend" && canRoll;
  const key = rolling ? rollingKey : metric;
  const series = games.map((g) => {
    const v = gameValue(g, key);
    return typeof v === "number" && Number.isFinite(v) ? v : null;
  });
  const values = series.filter((v): v is number => typeof v === "number");
  const rate = isFraction(metric);
  const summary = (x: SampleRow) =>
    column ? column.get(x.row) : average(x, metric);
  const readings = rows
    .map(summary)
    .filter((v): v is number => typeof v === "number");
  const peak = Math.max(0, ...readings);
  const fraction = column?.fraction ?? rate;
  const step = peak > 1 ? 10 ** Math.floor(Math.log10(peak)) : 1;
  const upper =
    Math.ceil(peak / step) * step || (readings.every((x) => x === 0) ? 1 : 0);
  const lower = Math.min(0, ...readings);
  const span = upper - lower || 1;
  const scale = (v: number) =>
    Number((fraction ? v * 100 : v).toFixed(2)) + (fraction ? "%" : "");
  const title =
    column?.title === "W–L" ? "Win %" : (column?.title ?? labels[metric]);
  // The chart can reorder the operands and can display extra measures.
  // Only the requested, verified pair carries a directional difference.
  const focused = plan && column === plan.requested[0] ? plan.gap : undefined;
  const directed = plan?.purpose === "difference" && focused;
  const delta = plan
    ? focused?.delta
    : rows.length === 2
      ? rows[0].result.differences?.[column?.key ?? metric]
      : undefined;
  const sampleLabel = (s: SampleRow) => plan?.label(s) ?? s.label;
  function switchView(next: string) {
    set(next);
    pick(undefined);
    if (next !== "Compare") load(item);
  }
  const direction = delta == null ? undefined : rows[delta < 0 ? 1 : 0]?.label;
  const difference =
    delta != null
      ? gap(column ?? { title, fraction }, Math.abs(delta))
          .replace(/^\+/, "")
          .replace(/^</, "less than ")
          .replace(/ pp$/, " percentage points")
      : "";
  const stat = metricLabel(metric as Metric) || gameLabel(metric);
  const label =
    view === "Compare"
      ? rows.length === 1
        ? rows[0].label
        : "Split comparison"
      : stat + (view === "Trend" ? " by game" : " distribution");
  const count = rows.reduce((n, x) => n + x.row.sample.performances, 0);
  const outcome = splitOutcome(item.result.request);
  const context = [
    item.row.player_name || item.row.team_name,
    seasonSpan(item.result.request).replace("-", "–") +
      " " +
      item.result.request.season_type.toLowerCase(),
    view === "Compare"
      ? sampleCount(count, outcome)
      : outcome !== "games" && outcome,
  ]
    .filter(Boolean)
    .join(" · ");
  function inspect(index: number) {
    const value = series[index];
    if (typeof value !== "number") return pick(undefined);
    const span = games.slice(rolling ? index - 4 : index, index + 1);
    const from = rolling ? span[0].game_date + " to " : "";
    pick({
      games: span,
      label:
        from +
        games[index].game_date +
        " · " +
        display(value, metric) +
        " " +
        gameLabel(metric),
    });
  }
  return (
    <section className="subpanel chart">
      <div className="spread">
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
      <div className="spread">
        <h3>{label}</h3>
        <select
          aria-label="Chart measure"
          value={view === "Compare" ? choice : metric}
          onChange={(e) => {
            measure(e.target.value);
            pick(undefined);
            roll(false);
          }}
        >
          {(view === "Compare" ? options : keys).map((k) => (
            <option key={k} value={k}>
              {view === "Compare"
                ? (requested.find((c) => keyOf(c) === k)?.title ?? labels[k])
                : gameLabel(k)}
            </option>
          ))}
        </select>
      </div>
      <small>{context}</small>
      {view === "Compare" ? (
        <>
          {delta != null && (
            <div className="chartDelta">
              <strong>
                {directed
                  ? directed.signed +
                    (directed.delta === 0 ? "" : " " + directed.unit)
                  : !delta
                    ? "Tie"
                    : difference + (fraction ? "" : " " + title)}
              </strong>
              <span>
                {directed
                  ? rows[0].label + " minus " + rows[1].label
                  : !delta
                    ? "Equal " + title
                    : direction?.startsWith("With")
                      ? "Higher " + direction.replace(/^W/, "w")
                      : direction + " higher"}
              </span>
            </div>
          )}
          <div className="compareBars">
            {rows.map((x) => {
              const value = summary(x);
              return (
                <button
                  type="button"
                  key={x.label}
                  disabled={!reveal}
                  onClick={() => reveal?.(x)}
                >
                  <div className="spread">
                    {sampleLabel(x)}
                    <small>
                      {sampleCount(x.row.sample.performances, outcome)}
                    </small>
                    <b>
                      {column?.title === "W–L" && value != null
                        ? column.show(x.row) + " · " + display(value, "win_pct")
                        : column
                          ? column.show(x.row)
                          : display(value, metric)}
                    </b>
                  </div>
                  {value != null && (
                    <div className="barTrack">
                      <span
                        style={{
                          marginLeft:
                            (100 * (Math.min(value, 0) - lower)) / span + "%",
                          width: (100 * Math.abs(value)) / span + "%",
                        }}
                      />
                      {lower < 0 && upper > 0 && (
                        <i style={{ left: (100 * -lower) / span + "%" }} />
                      )}
                    </div>
                  )}
                </button>
              );
            })}
            <div className="spread chartTicks">
              <small>{scale(lower)}</small>
              <small>{scale((upper + lower) / 2)}</small>
              <small>
                {scale(upper)} {title}
              </small>
            </div>
          </div>
          <div className="spread chartFoot">
            <small>Choose a bar to see games.</small>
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
            <label className="chartSample">
              Sample
              <select
                value={side}
                onChange={(e) => {
                  const n = Number(e.target.value);
                  select(n);
                  pick(undefined);
                  load(rows[n]);
                }}
              >
                {rows.map((x, i) => (
                  <option key={x.label} value={i}>
                    {sampleLabel(x)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {!log?.games ? (
            <LogProgress
              item={item}
              source={source}
              refresh={refresh}
              resume={() => load(item)}
            />
          ) : (
            <>
              <small>
                {sampleCount(games.length, outcome)}
                {rolling
                  ? " · " + plural(values.length, "complete window")
                  : games.length !== values.length
                    ? " · " +
                      plural(games.length - values.length, "game") +
                      " without a recorded value"
                    : ""}
              </small>
              {view === "Trend" ? (
                <>
                  <div className="spread lineLegend">
                    {average(item, metric) != null && (
                      <small>
                        — {display(average(item, metric), metric)}{" "}
                        {labels[metric]} overall
                      </small>
                    )}
                    {canRoll && (
                      <label>
                        <input
                          type="checkbox"
                          aria-label="Rolling five qualifying games"
                          checked={rolling}
                          onChange={(e) => {
                            roll(e.target.checked);
                            pick(undefined);
                          }}
                        />
                        5-game average
                      </label>
                    )}
                  </div>
                  {games.length < 5 && wantRolling && (
                    <small>
                      Showing individual games. Rolling five needs five
                      qualifying games.
                    </small>
                  )}
                  {rolling && rate && (
                    <small>
                      Rate from combined totals over each five-game window.
                    </small>
                  )}
                  <TrendLine
                    series={series}
                    games={games}
                    metric={metric}
                    selected={selection?.games.at(-1)}
                    inspect={inspect}
                    mean={average(item, metric)}
                  />
                  <label className="pointPicker">
                    {rolling ? "Window ending" : "Inspect game"}
                    <select
                      value={selection?.games.at(-1)?.game_id ?? ""}
                      onChange={(e) =>
                        inspect(
                          games.findIndex((g) => g.game_id === e.target.value),
                        )
                      }
                    >
                      <option value="">Choose a date</option>
                      {games.map((g, i) => (
                        <option
                          key={g.game_id}
                          value={g.game_id}
                          disabled={typeof series[i] !== "number"}
                        >
                          {g.game_date} · {display(series[i], metric)}{" "}
                          {gameLabel(metric)}
                        </option>
                      ))}
                    </select>
                  </label>
                </>
              ) : (
                <Histogram
                  games={games}
                  series={series}
                  metric={metric}
                  pick={pick}
                  selection={selection?.games}
                />
              )}
              {selection && (
                <>
                  <p aria-live="polite">{selection.label}</p>
                  <GameLog
                    columns={source.columns}
                    key={selection.games[0].game_id}
                    games={selection.games}
                    metric={metric}
                    result={item.result}
                    hide={() => pick(undefined)}
                  />
                </>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
