import LogProgress from "./LogProgress";
import type { GameLogs } from "./useGameLogs";
import { useState } from "react";
import type { Game } from "../../api/search";
import { seasonSpan } from "../../lib/search";
import { gameValue, gameLabel, logMetric, type SampleRow } from "./logs";
import { display, isFraction, labels, splitGap } from "./split";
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
  const keys = [
    ...new Set([first, "pts", "reb", "ast", ...Object.keys(labels)]),
  ].filter((k) => labels[k] && rows.some((x) => x.row.line?.[k] != null));
  const [view, set] = useState("Compare"),
    [side, select] = useState(0),
    [metric, measure] = useState<string>(keys[0]);
  const [rolling, roll] = useState(false),
    [points, pick] = useState<Game[]>([]);
  const item = rows[side],
    log = source.logs[item.key ?? item.label];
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
  const rate = isFraction(metric);
  const width = rate ? 10 : metric === "pts" ? 5 : 2;
  const tick = (n: number) => (rate ? n + "%" : n);
  if (view === "Distribution")
    games.forEach((g, i) => {
      const v = series[i];
      if (typeof v !== "number") return;
      const edge = Math.floor((rate ? 100 * v : v) / width) * width;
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
              if (k !== "Compare") load(item);
            }}
          >
            {k}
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
          value={metric}
          onChange={(e) => {
            measure(e.target.value);
            pick([]);
            roll(false);
          }}
        >
          {keys.map((k) => (
            <option key={k} value={k}>
              {view === "Compare" ? labels[k] : gameLabel(k)}
            </option>
          ))}
        </select>
      </div>
      {view === "Compare" ? (
        <>
          {delta != null && <p>{splitGap(delta, metric, rows)}</p>}
          {rows.map((x) => (
            <button key={x.label} onClick={() => reveal(x)}>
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
            Scale {display(lower, metric)} to {display(upper, metric)}{" "}
            {labels[metric]} · Choose a bar for games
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
                {games.length} games · {values.length} measurements
              </small>
              {view === "Trend" ? (
                <>
                  {games.length >= 5 &&
                    games.some(
                      (g) =>
                        g.stats && Object.hasOwn(g.stats, "rolling5_" + metric),
                    ) && (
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
                      {tick(edge)} to under {tick(edge + width)} ·{" "}
                      {group.length} games
                      <meter min={0} max={games.length} value={group.length} />
                    </button>
                  ))
              )}
              {points.length > 0 && (
                <>
                  <p>
                    {points.at(-1)?.game_date} ·{" "}
                    {display(gameValue(points.at(-1)!, key), metric)}{" "}
                    {gameLabel(metric)}
                  </p>
                  <GameLog
                    columns={source.columns}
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
