import LogProgress from "./LogProgress";
import type { GameLogs } from "./useGameLogs";
import { useState } from "react";
import type { Game } from "../../api/search";
import { plural } from "../../lib/resultDisplay";
import { seasonSpan } from "../../lib/search";
import { gameValue, gameLabel, logMetric, type SampleRow } from "./logs";
import { display, isFraction, labels, splitGap } from "./split";
import { splitColumns, gap } from "./boardColumns";
import { GameLog } from "./Games";

export default function Chart({
  rows,
  source,
  refresh,
  reveal,
}: {
  rows: SampleRow[];
  source: GameLogs;
  refresh: () => void;
  reveal: (row: SampleRow) => void;
}) {
  const load = (sample: SampleRow) => source.expand(sample, false, true);
  const first = logMetric(rows[0].result);
  // A total and a per-game value can refer to the very same box field.
  // Compare the requested columns. Trends still use individual games.
  const requested = splitColumns(
    rows[0].result,
    "Compact",
    [],
  ).requested.filter((c) => rows.some((s) => c.get(s.row) != null));
  const keyOf = (c: (typeof requested)[number]) =>
    c.title.startsWith("Total ") ? "total_" + c.metric : c.metric;
  const keys = [
    ...new Set([
      first,
      ...requested.map((c) => c.metric),
      "pts",
      "reb",
      "ast",
      ...Object.keys(labels),
    ]),
  ].filter((k) => labels[k] && rows.some((x) => x.row.line?.[k] != null));
  const options = [...new Set([...requested.map(keyOf), ...keys])];
  const [view, set] = useState("Compare"),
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
      : (keys.find((key) => key === (column?.metric ?? choice)) ??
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
  const series = games.map((g) => gameValue(g, key));
  const values = series.filter((v): v is number => typeof v === "number");
  const max = Math.max(1, ...values),
    min = Math.min(0, ...values);
  const counts = new Map<number, Game[]>();
  const rate = isFraction(metric);
  const width = rate ? 10 : metric === "pts" ? 5 : 2;
  const tick = (n: number) => (rate ? n + "%" : n);
  const band = (edge: number) => tick(edge) + " to under " + tick(edge + width);
  if (view === "Distribution")
    games.forEach((g, i) => {
      const v = series[i];
      if (typeof v !== "number") return;
      const edge = Math.floor((rate ? 100 * v : v) / width) * width;
      counts.set(edge, [...(counts.get(edge) || []), g]);
    });
  const summary = (x: SampleRow) =>
    column ? column.get(x.row) : x.row.line?.[metric];
  const readings = rows
    .map(summary)
    .filter((v): v is number => typeof v === "number");
  const upper = Math.max(1, ...readings),
    lower = Math.min(0, ...readings);
  const total = choice.startsWith("total_");
  const scale = (n: number) =>
    total
      ? String(n)
      : display(n, column?.title === "W–L" ? "win_pct" : metric);
  const title =
    column?.title === "W–L" ? "Win %" : (column?.title ?? labels[metric]);
  // The response may include a companion sample outside this view.
  const delta =
    rows.length === 2
      ? rows[0].result.differences?.[column?.key ?? metric]
      : undefined;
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
            onClick={() => {
              set(k);
              pick(undefined);
              if (k !== "Compare") load(item);
            }}
          >
            {k === "Compare" && rows.length === 1 ? "Summary" : k}
          </button>
        ))}
      </div>
      <div className="spread">
        <h3>
          {item.row.player_name || item.row.team_name} ·{" "}
          {seasonSpan(item.result.request)}
        </h3>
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
      {view === "Compare" ? (
        <>
          {delta != null && (
            <p>
              {column
                ? rows[0].label +
                  " minus " +
                  rows[1].label +
                  " · " +
                  title +
                  " " +
                  gap(column, delta)
                : splitGap(delta, metric, rows)}
            </p>
          )}
          {rows.map((x) => (
            <button key={x.label} onClick={() => reveal(x)}>
              <div className="spread">
                {x.label}
                <small>{plural(x.row.sample.performances, "game")}</small>
                <b>
                  {column ? column.show(x.row) : display(summary(x), metric)}
                </b>
              </div>
              {summary(x) != null && (
                <meter min={lower} max={upper} value={summary(x)!} />
              )}
            </button>
          ))}
          <small>
            Scale {scale(lower)} to {scale(upper)} {title} · Choose a bar for
            games
          </small>
        </>
      ) : (
        <>
          <label>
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
                  {x.label}
                </option>
              ))}
            </select>
          </label>
          {!log?.games ? (
            <LogProgress item={item} source={source} refresh={refresh} />
          ) : (
            <>
              <small>
                {plural(games.length, "game")} ·{" "}
                {plural(values.length, "measurement")}
              </small>
              {view === "Trend" ? (
                <>
                  {canRoll && (
                    <label>
                      Rolling five qualifying games
                      <input
                        type="checkbox"
                        checked={rolling}
                        onChange={(e) => {
                          roll(e.target.checked);
                          pick(undefined);
                        }}
                      />
                    </label>
                  )}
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
                  <small>
                    Oldest to newest · {display(min, metric)} to{" "}
                    {display(max, metric)} {gameLabel(metric)}
                  </small>
                  <div className="spread">
                    <small>{games[0]?.game_date}</small>
                    <small>{games.at(-1)?.game_date}</small>
                  </div>
                  <div className="bars">
                    {games.map((g, i) => {
                      const v = series[i];
                      return (
                        <button
                          key={g.game_id}
                          aria-pressed={
                            selection?.games.at(-1)?.game_id === g.game_id
                          }
                          disabled={typeof v !== "number"}
                          aria-label={
                            g.game_date +
                            " " +
                            metric +
                            " " +
                            (v == null
                              ? "unavailable"
                              : rate
                                ? display(v, metric)
                                : v)
                          }
                          onClick={() => inspect(i)}
                        >
                          {typeof v === "number" && (
                            <span
                              style={{
                                bottom:
                                  (100 * (Math.min(v, 0) - min)) / (max - min) +
                                  "%",
                                height:
                                  Math.max(
                                    1,
                                    (100 * Math.abs(v)) / (max - min),
                                  ) + "%",
                              }}
                            />
                          )}
                        </button>
                      );
                    })}
                  </div>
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
                Array.from(counts)
                  .sort(([a], [b]) => a - b)
                  .map(([edge, group]) => (
                    <button
                      key={edge}
                      onClick={() =>
                        pick({
                          games: group,
                          label:
                            band(edge) +
                            " " +
                            gameLabel(metric) +
                            " · " +
                            plural(group.length, "game"),
                        })
                      }
                    >
                      {band(edge)} · {plural(group.length, "game")}
                      <meter min={0} max={games.length} value={group.length} />
                    </button>
                  ))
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
