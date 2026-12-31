import type { SplitPlan } from "./presentation";
import LogProgress from "./LogProgress";
import type { GameLogs } from "./useGameLogs";
import { useState } from "react";
import type { Game, Metric } from "../../api/search";
import { plural } from "../../lib/resultDisplay";
import { describeScope, metricLabel, opposingPair } from "../../lib/search";
import { cardText } from "./cardText";
import { gameScope, sampleParts } from "./gameScope";
import { singleSample } from "./singleSample";
import { attemptField } from "../../lib/statLines";
import {
  gameCell,
  gameValue,
  gameLabel,
  logMetric,
  type SampleRow,
} from "./logs";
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

// Each bar already names its sample and game count. Two players can
// play in the same game, so their appearances are never a shared GP.
function chartScope({ result }: SampleRow, plan?: SplitPlan) {
  if (plan)
    return {
      context: [plan.competition, plan.constraints].filter(Boolean).join(" · "),
    };
  const { game_ids, ...q } = result.request;
  // Win and venue belong next to the count unless a window makes order
  // significant. Preserve the ordered description for any complex sample.
  const window =
    singleSample(result) &&
    q.steps.some((s) => "last" in s) &&
    gameScope(result);
  const simple = !q.period && sampleParts(q.steps, result);
  const scope = describeScope(
    window
      ? { ...q, steps: [], opponent_ids: undefined, team_ids: undefined }
      : simple
        ? { ...q, steps: [] }
        : q,
    result.identities,
    true,
    false,
    "game",
  ).replace(/\b(\d{4})-(\d\d)\b(?!-)/g, "$1–$2");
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
  const point = (i: number) =>
    rolling ? display(series[i], metric) : gameCell(games[i], metric);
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
  const field = metricLabel(metric as Metric) || gameLabel(metric);
  const stat =
    q.subject === "team"
      ? "Team " +
        field.replace(/^[A-Z](?=[a-z])/, (letter) => letter.toLowerCase())
      : field;
  const label =
    view !== "Compare"
      ? stat + (view === "Trend" ? " by game" : " distribution")
      : plan
        ? plan.player || "Split comparison"
        : single
          ? item.label
          : q.subject === "team"
            ? "Team comparison"
            : "Player comparison";
  const outcome = splitOutcome(item.result.request);
  const scope = chartScope(item, plan);
  const headToHead =
    rows.length === 2 && q.steps.some((step) => opposingPair(q, step));
  const context = [
    view !== "Compare" &&
      (plan
        ? plan.player
        : headToHead
          ? rows.map((r) => r.label).join(" vs ")
          : single && item.label),
    scope.context,
  ]
    .filter(Boolean)
    .join(" · ");
  const attempts = attemptField(metric);
  const empty =
    !rolling && attempts
      ? games.filter((g, i) => series[i] == null && g.stats?.[attempts] === 0)
          .length
      : 0;
  const missing = games.length - values.length - empty;
  const details = rolling
    ? [plural(values.length, "complete window")]
    : [
        empty && plural(empty, "game") + " with no attempts",
        missing && plural(missing, "game") + " without a recorded value",
      ];
  const selected = selection?.games.at(-1);
  const pickerLabel = rolling ? "Window ending" : "Inspect game";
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
        point(index) +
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
      <small>{cardText(context)}</small>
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
                    {!single && <span>{sampleLabel(x)}</span>}
                    <small>
                      {cardText(
                        scope.recent ??
                          sampleCount(x.row.sample.performances, outcome),
                      )}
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
            {reveal && <small>Choose a bar to see games.</small>}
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
                {cardText(
                  [
                    scope.recent ?? sampleCount(games.length, outcome),
                    ...details,
                  ]
                    .filter(Boolean)
                    .join(" · "),
                )}
              </small>
              {view === "Trend" ? (
                <>
                  <div className="spread lineLegend">
                    {average(item, metric) != null && (
                      <small>
                        — {display(average(item, metric), metric)}{" "}
                        {labels[metric]} in this sample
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
                    selected={selected}
                    inspect={inspect}
                    point={point}
                    mean={average(item, metric)}
                  />
                  <label className="pointPicker">
                    <span>
                      {pickerLabel}
                      {selected && !rolling && (
                        <strong>
                          {gameCell(selected, metric)} {gameLabel(metric)}
                        </strong>
                      )}
                    </span>
                    <select
                      aria-label={pickerLabel}
                      value={selected?.game_id ?? ""}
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
                          {g.game_date}
                          {g.game_id !== selected?.game_id &&
                            " · " + point(i) + " " + gameLabel(metric)}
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
                  <p
                    aria-live="polite"
                    className={
                      view === "Trend" && !rolling
                        ? "pointAnnouncement"
                        : undefined
                    }
                  >
                    {selection.label}
                  </p>
                  <GameLog
                    columns={source.columns}
                    key={selection.games[0].game_id}
                    games={selection.games}
                    metric={metric}
                    plotted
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
