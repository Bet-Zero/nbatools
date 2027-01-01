import { shortDate, dateSpan } from "../../lib/displayDates";
import { useState } from "react";
import type { Game } from "../../api/search";
import type { GameOrigin } from "./GameScore";
import { cardText } from "./cardText";
import { plural } from "../../lib/resultDisplay";
import { attemptField } from "../../lib/statLines";
import { display, isFraction, labels } from "./split";
import { gameCell, gameValue, gameLabel } from "./logs";
import { Histogram, TrendLine } from "./ChartViews";
import { GameLog } from "./Games";

// Visualize only the verified sample. Sorting a copy preserves both
// wire order and the independently sorted inline log.
export default function GamePlot({
  records,
  margin,
  origin,
  view,
  metric,
  fields,
  count,
  mean,
  displayMean,
  unit,
  wantRolling,
  roll,
}: {
  records: Game[];
  margin?: (value: number) => string;
  origin: GameOrigin;
  view: string;
  metric: string;
  fields?: string[];
  count?: string;
  mean?: number | null;
  displayMean?: string;
  unit?: string;
  wantRolling: boolean;
  roll: (b: boolean) => void;
}) {
  const [choice, setChoice] = useState<{
    label: string;
    metric: string;
    generation: string;
    view: string;
    indices: number[];
    sample: Game[];
    series: (number | null)[];
  }>();
  const games = [...records].sort(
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
  const point = (i: number) => {
    const value = series[i];
    if (margin && !rolling && value != null) return margin(value);
    return (
      (rolling ? display(value, metric) : gameCell(games[i], metric)) +
      " " +
      gameLabel(metric)
    );
  };
  const values = series.filter((v): v is number => typeof v === "number");
  const rate = isFraction(metric);
  const attempts = attemptField(metric);
  const empty =
    !rolling && attempts
      ? games.filter((g, i) => series[i] == null && g.stats?.[attempts] === 0)
          .length
      : 0;
  const prior =
    metric === "gap" && !rolling
      ? games.filter((g) => g.stats?.gap === null).length
      : 0;
  const missing = games.length - values.length - empty - prior;
  const details = rolling
    ? [plural(values.length, "complete window")]
    : [
        empty &&
          plural(empty, "game") +
            (metric === "fta_rate"
              ? " with no field goal attempts"
              : " with no attempts"),
        prior && plural(prior, "game") + " without an earlier selection",
        missing && plural(missing, "game") + " without a recorded value",
      ];
  // Rate plots rebuild their game objects as the log opens. Bind the
  // selection to the chronological IDs and exact plotted observations.
  // A bucket or rolling window cannot survive a change in its sample.
  const selection =
    choice &&
    choice.metric === key &&
    choice.view === view &&
    choice.generation === origin.generation &&
    choice.sample.length === games.length &&
    games.every((g, i) => {
      const prev = choice.sample[i];
      return (
        g.game_id === prev.game_id &&
        g.game_date === prev.game_date &&
        g.player_id === prev.player_id &&
        g.team_id === prev.team_id &&
        series[i] === choice.series[i]
      );
    })
      ? {
          label: choice.label,
          games: choice.indices.map((i) => games[i]),
          last: choice.indices.at(-1)!,
        }
      : undefined;
  const selected = selection && games[selection.last];
  function pick(item?: { games: Game[]; label: string }) {
    if (!item?.games.length) return setChoice(undefined);
    const ids = new Set(item.games.map((g) => g.game_id));
    const indices = games.flatMap((g, i) => (ids.has(g.game_id) ? [i] : []));
    if (indices.length !== ids.size || ids.size !== item.games.length)
      return setChoice(undefined);
    setChoice({
      indices,
      label: item.label,
      metric: key,
      view,
      generation: origin.generation,
      sample: games,
      series,
    });
  }
  const pickerLabel = rolling ? "Window ending" : "Inspect game";
  function inspect(index: number) {
    const value = series[index];
    if (typeof value !== "number") return pick(undefined);
    const span = games.slice(rolling ? index - 4 : index, index + 1);
    pick({
      games: span,
      label:
        dateSpan(span[0].game_date, games[index].game_date) +
        " · " +
        point(index),
    });
  }
  return (
    <>
      <small>
        {cardText(
          [count ?? plural(games.length, "game"), ...details]
            .filter(Boolean)
            .join(" · "),
        )}
      </small>
      {view === "Trend" ? (
        <>
          <div className="spread lineLegend">
            {mean != null && (
              <small>
                — {displayMean ?? display(mean, metric)}{" "}
                {unit ?? labels[metric]} in this sample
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
              Showing individual games. Rolling five needs five qualifying
              games.
            </small>
          )}
          {rolling && rate && (
            <small>Rate from combined totals over each five-game window.</small>
          )}
          <TrendLine
            series={series}
            games={games}
            metric={metric}
            selected={selected}
            inspect={inspect}
            point={point}
            mean={mean}
          />
          <label className="pointPicker">
            <span>
              {pickerLabel}
              {selection && !rolling && (
                <strong>{point(selection.last)}</strong>
              )}
            </span>
            <select
              aria-label={pickerLabel}
              value={selected?.game_id ?? ""}
              onChange={(e) =>
                inspect(games.findIndex((g) => g.game_id === e.target.value))
              }
            >
              <option value="">Choose a date</option>
              {games.map((g, i) => (
                <option
                  key={g.game_id}
                  value={g.game_id}
                  disabled={typeof series[i] !== "number"}
                >
                  {shortDate(g.game_date)}
                  {g.game_id !== selected?.game_id && " · " + point(i)}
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
              view === "Trend" && !rolling ? "pointAnnouncement" : undefined
            }
          >
            {selection.label}
          </p>
          <GameLog
            sourceLabel={selection.label}
            columns={fields}
            key={selection.games[0].game_id}
            games={selection.games}
            metric={metric}
            plotted
            result={origin}
            hide={() => pick(undefined)}
          />
        </>
      )}
    </>
  );
}
