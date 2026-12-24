import { useState } from "react";
import type { Game } from "../../api/search";
import { gameValue, type SampleRow } from "./logs";
import { display, labels } from "./split";
import { GameLog } from "./Games";

export default function Chart({
  rows,
  logs,
  load,
}: {
  rows: SampleRow[];
  logs: Record<string, { games?: Game[]; error?: string }>;
  load: (row: SampleRow, reveal: boolean) => void;
}) {
  const [view, set] = useState("Compare"),
    [side, select] = useState(0),
    [metric, measure] = useState<string>(rows[0].result.request.metric);
  const [rolling, roll] = useState(false),
    [points, pick] = useState<Game[]>([]);
  const item = rows[side],
    log = logs[item.label];
  const games = [...(log?.games || [])].sort(
    (a, b) =>
      a.game_date.localeCompare(b.game_date) ||
      a.game_id.localeCompare(b.game_id),
  );
  const key = rolling && view === "Trend" ? "rolling5_" + metric : metric;
  const series = games.map((g) => gameValue(g, key));
  const values = series.filter((v): v is number => typeof v === "number");
  const max = Math.max(1, ...values),
    min = Math.min(0, ...values);
  const counts = new Map<number, Game[]>();
  const width = metric === "pts" ? 5 : 2;
  if (view === "Distribution")
    games.forEach((g, i) => {
      const v = series[i];
      if (typeof v !== "number") return;
      const edge = Math.floor(v / width) * width;
      counts.set(edge, [...(counts.get(edge) || []), g]);
    });
  const averages = rows
    .map((x) => x.row.line?.[metric])
    .filter((v): v is number => typeof v === "number");
  const upper = Math.max(1, ...averages),
    lower = Math.min(0, ...averages);
  const delta = rows[0].result.differences?.[metric];
  return (
    <section className="subpanel chart">
      <div className="spread">
        {["Compare", "Trend", "Distribution"].map((k) => (
          <button
            key={k}
            aria-pressed={k === view}
            onClick={() => {
              set(k);
              pick([]);
              if (k !== "Compare") load(item, false);
            }}
          >
            {k}
          </button>
        ))}
      </div>
      <div className="spread">
        <h3>
          {item.row.player_name} · {item.result.request.season}
        </h3>
        <select
          aria-label="Chart measure"
          value={metric}
          onChange={(e) => {
            measure(e.target.value);
            pick([]);
            roll(false);
          }}
        >
          {[
            ...new Set([rows[0].result.request.metric, "pts", "reb", "ast"]),
          ].map((k) => (
            <option key={k} value={k}>
              {view === "Compare" ? labels[k] : k.toUpperCase()}
            </option>
          ))}
        </select>
      </div>
      {view === "Compare" ? (
        <>
          {delta != null && (
            <p>
              {delta === 0
                ? "Equal averages"
                : (Math.abs(delta) < 0.05
                    ? "Under 0.1"
                    : display(Math.abs(delta), metric)) +
                  " " +
                  labels[metric] +
                  " higher · " +
                  rows[delta > 0 ? 0 : 1].label}
            </p>
          )}
          {rows.map((x) => (
            <button key={x.label} onClick={() => load(x, true)}>
              <div className="spread">
                {x.label}
                <small>{x.row.sample.performances} games</small>
                <b>{display(x.row.line?.[metric], metric)}</b>
              </div>
              {x.row.line?.[metric] != null && (
                <meter min={lower} max={upper} value={x.row.line[metric]} />
              )}
            </button>
          ))}
          <small>
            Scale {lower.toFixed(1)} to {upper.toFixed(1)} {labels[metric]} ·
            Choose a bar for games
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
                pick([]);
                load(rows[n], false);
              }}
            >
              {rows.map((x, i) => (
                <option key={x.label} value={i}>
                  {x.label}
                </option>
              ))}
            </select>
          </label>
          {log?.error ? (
            <p role="alert">
              {log.error}
              <button onClick={() => load(item, false)}>Retry</button>
            </p>
          ) : !log?.games ? (
            "Loading sample…"
          ) : (
            <>
              <small>
                {games.length} games · {values.length} measurements
              </small>
              {view === "Trend" ? (
                <>
                  {["pts", "reb", "ast"].includes(metric) && (
                    <label>
                      Rolling five qualifying games
                      <input
                        type="checkbox"
                        checked={rolling}
                        onChange={(e) => {
                          roll(e.target.checked);
                          pick([]);
                        }}
                      />
                    </label>
                  )}
                  <small>
                    Oldest to newest · {min.toFixed(1)} to {max.toFixed(1)}{" "}
                    {metric.toUpperCase()}
                  </small>
                  <div className="bars">
                    {games.map((g, i) => {
                      const v = series[i];
                      return (
                        <button
                          key={g.game_id}
                          disabled={typeof v !== "number"}
                          aria-label={
                            g.game_date +
                            " " +
                            metric +
                            " " +
                            (v ?? "unavailable")
                          }
                          onClick={() =>
                            pick(rolling ? games.slice(i - 4, i + 1) : [g])
                          }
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
                </>
              ) : (
                Array.from(counts)
                  .sort(([a], [b]) => a - b)
                  .map(([edge, group]) => (
                    <button key={edge} onClick={() => pick(group)}>
                      {edge} to under {edge + width} · {group.length} games
                      <meter min={0} max={games.length} value={group.length} />
                    </button>
                  ))
              )}
              {points.length > 0 && (
                <>
                  <p>
                    {points.at(-1)?.game_date} ·{" "}
                    {display(gameValue(points.at(-1)!, key), metric)}{" "}
                    {metric.toUpperCase()}
                  </p>
                  <GameLog
                    key={points[0].game_id}
                    games={points}
                    metric={metric}
                    result={item.result}
                    hide={() => pick([])}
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
