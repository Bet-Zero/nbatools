import Icon from "./Icon";
import { gameContext } from "../../lib/gameContext";
import type { Game } from "../../api/search";
import { plural } from "../../lib/resultDisplay";
import { display, isFraction } from "./split";
import { gameLabel } from "./logs";
import { shortDate } from "./gameScope";

// The native chooser keeps touch, keyboard and screen reader behavior.
// Its selected label needs to wrap when participant names or text grow.
export function ChartSample({
  labels,
  side,
  select,
}: {
  labels: string[];
  side: number;
  select: (i: number) => void;
}) {
  const current = labels[side] === undefined ? 0 : side;
  return (
    <label className="chartSample">
      Sample
      <span className="samplePicker">
        <span aria-hidden="true">{labels[current]}</span>
        <Icon name="down" size={15} />
        <select
          aria-label="Sample"
          value={current}
          onChange={(e) => select(Number(e.target.value))}
        >
          {labels.map((label, i) => (
            <option key={i} value={i}>
              {label}
            </option>
          ))}
        </select>
      </span>
    </label>
  );
}

export function TrendLine({
  series,
  games,
  metric,
  selected,
  inspect,
  point,
  mean,
}: {
  series: (number | null | undefined)[];
  games: Pick<Game, "game_id" | "game_date">[];
  metric: string;
  selected?: Pick<Game, "game_id" | "game_date">;
  inspect: (i: number) => void;
  point: (i: number) => string;
  mean?: number | null;
}) {
  const rate = isFraction(metric) || gameContext(metric)?.percentage;
  const data = series.filter((n): n is number => typeof n === "number");
  if (!data.length) return <p>No recorded values for these games.</p>;
  const high = Math.max(...data, mean ?? 0),
    low = Math.min(0, ...data, mean ?? 0);
  const magnitude = Math.max(0.01, Math.abs(low), Math.abs(high));
  const unit = 10 ** Math.floor(Math.log10(magnitude));
  const tick =
    unit * (magnitude / unit > 5 ? 2 : magnitude / unit > 2 ? 1 : 0.5);
  const upper = Math.max(0, Math.ceil(high / tick) * tick);
  const lower = Math.min(0, Math.floor(low / tick) * tick);
  const max = upper === lower ? 1 : upper;
  const x = (i: number) => (100 * (i + 0.5)) / games.length;
  const y = (v: number) => (100 * (max - v)) / (max - lower);
  const paths = series
    .map((v, i) =>
      v == null ? "" : (series[i - 1] == null ? "M" : "L") + x(i) + " " + y(v),
    )
    .join(" ");
  return (
    <>
      <div className="trendPlot">
        <div className="axisLabels">
          {[0, 1, 2, 3, 4].map((i) => {
            const value = max - ((max - lower) * i) / 4;
            return (
              <small key={i}>
                {rate ? display(value, metric) : Number(value.toFixed(2))}
              </small>
            );
          })}
        </div>
        <div className="trendLines">
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {[0, 25, 50, 75, 100].map((t) => (
              <path
                key={t}
                d={"M0 " + t + "H100"}
                stroke="var(--line)"
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {lower < 0 && (
              <path
                d={"M0 " + y(0) + "H100"}
                stroke="var(--text-secondary)"
                vectorEffect="non-scaling-stroke"
              />
            )}
            {mean != null && (
              <path
                d={"M0 " + y(mean) + "H100"}
                stroke="var(--text-secondary)"
                strokeDasharray="4 4"
                vectorEffect="non-scaling-stroke"
              />
            )}
            <path
              d={paths}
              fill="none"
              stroke="var(--ink)"
              strokeWidth={2}
              strokeLinejoin="round"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
          {games.map((g, i) => {
            const v = series[i];
            const label =
              shortDate(g.game_date) +
              " · " +
              (v == null ? "Unavailable" : point(i));
            return (
              <button
                key={g.game_id}
                type="button"
                aria-pressed={g === selected}
                title={label}
                aria-label={label}
                disabled={v == null}
                onClick={() => inspect(i)}
              >
                {v != null && <span style={{ top: y(v) + "%" }} />}
              </button>
            );
          })}
        </div>
      </div>
      <div className="spread chartDates">
        <small>{shortDate(games[0].game_date)}</small>
        {games.length > 1 && (
          <small>{shortDate(games.at(-1)!.game_date)}</small>
        )}
      </div>
    </>
  );
}
export function Histogram<T>({
  games,
  series,
  metric,
  pick,
  selection,
}: {
  games: T[];
  series: (number | null | undefined)[];
  metric: string;
  pick: (s: { games: T[]; label: string }) => void;
  selection?: T[];
}) {
  const rate = isFraction(metric) || gameContext(metric)?.percentage;
  const values = series.filter((v): v is number => v != null);
  if (!values.length) return <p>No recorded values for these games.</p>;
  const scaled = (n: number) => (isFraction(metric) ? 100 * n : n);
  const width = rate ? 10 : metric === "pts" ? 5 : 2;
  const step =
    width *
    Math.max(
      1,
      Math.ceil(
        (scaled(Math.max(...values)) - scaled(Math.min(...values))) /
          (width * 6),
      ),
    );
  // Perfect shooting belongs in the last inclusive bin. Efficiency
  // measures such as eFG% may legitimately exceed 100%.
  const bounded =
    ["fg_pct", "fg3_pct", "ft_pct"].includes(metric) &&
    values.every((v) => v >= 0 && v <= 1);
  const counts = new Map<number, T[]>();
  games.forEach((g, i) => {
    const v = series[i];
    if (v == null) return;
    const edge =
      bounded && v === 1 ? 100 - step : Math.floor(scaled(v) / step) * step;
    const group = counts.get(edge) ?? [];
    group.push(g);
    counts.set(edge, group);
  });
  const min = Math.min(...counts.keys()),
    max = Math.max(...counts.keys());
  const integer = !rate && values.every(Number.isInteger);
  const tick = (n: number) => String(n).replace("-", "−") + (rate ? "%" : "");
  const peak = Math.max(...Array.from(counts.values(), (g) => g.length));
  return (
    <div className="buckets">
      {Array.from({ length: (max - min) / step + 1 }, (_, i) => {
        const lo = min + step * i,
          hi = lo + step;
        const group = counts.get(lo) ?? [];
        const closed = bounded && hi === 100;
        const band = tick(lo) + (closed ? " to " : " to under ") + tick(hi);
        const total = plural(group.length, "game");
        return (
          <button
            type="button"
            key={lo}
            aria-pressed={
              !!selection && group.length > 0 && selection[0] === group[0]
            }
            aria-label={band + " · " + total}
            disabled={!group.length}
            onClick={() =>
              pick({
                games: group,
                label: band + " " + gameLabel(metric) + " · " + total,
              })
            }
          >
            <strong>{group.length}</strong>
            <i
              style={
                { "--portion": group.length / peak } as React.CSSProperties
              }
            />
            <small>
              {tick(lo)}
              {integer && lo < 0 ? " to " : integer || closed ? "–" : "–<"}
              {tick(integer ? hi - 1 : hi)}
            </small>
          </button>
        );
      })}
    </div>
  );
}
