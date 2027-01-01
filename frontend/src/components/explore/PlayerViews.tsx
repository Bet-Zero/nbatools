import { seasonDashes } from "../../lib/displayDates";
import { notice } from "../../api/notes";
import { useContext, type CSSProperties } from "react";
import type { Game, GameResult, Metric, ResultRow } from "../../api/search";
import { metricLabel, describeScope } from "../../lib/search";
import { plural } from "../../lib/resultDisplay";
import { Settings } from "../../hooks/preferences";
import { gameValue, gameLabel, type SampleRow } from "./logs";
import { display, labels, resultFilter } from "./split";
import Art from "./Art";
import { rowArt } from "./artwork";
import {
  name,
  supportingAverage,
  tableColumns,
  type Column,
} from "./boardColumns";
import "./player.css";

import { club } from "./leader";
import { singleSubject } from "./singleSample";
function Identity({
  row,
  result,
  alternate = false,
}: {
  row: ResultRow;
  result: GameResult;
  alternate?: boolean;
}) {
  const team = club(row);
  const { accent } = useContext(Settings);
  const teams = row.team_abbrs
    ?.map(
      (code) =>
        result.identities?.teams.find((t) => t.abbr === code)?.name || code,
    )
    .join(" · ");
  return (
    <div
      className="playerIdentity"
      style={{ "--ink": accent(team, alternate) } as CSSProperties}
    >
      <span className="playerPortrait">
        {row.player_id ? (
          <Art
            kind="portrait"
            {...rowArt(row, result.request)}
            label={name(row)}
            alternate={alternate}
          />
        ) : (
          <Art kind="mark" {...rowArt(row, result.request)} label={team} />
        )}
      </span>
      <div>
        <h2>{name(row)}</h2>
        {row.player_id && teams && <small>{teams}</small>}
      </div>
    </div>
  );
}

export function PlayerHeading({
  item,
  cols,
  total,
}: {
  item: SampleRow;
  cols: Column[];
  total: number;
}) {
  const { row, result } = item;
  // The identity and the stat line are already visible. Keep filters,
  // evaluation order and qualifications, including limits on coverage.
  const identified = singleSubject(result) && result.rows[0] === row;
  const career =
    identified && result.request.end_season && !!notice(result, "career");
  return (
    <>
      <div className="profileHeading">
        <Identity row={row} result={result} />
        {row.rank != null && (
          <div className="rankBadge">
            <b>
              {(row.tied ?? 0) > 1 ? "T" : "#"}
              {row.rank}
            </b>
            {row.rank <= total && " of " + total}
          </div>
        )}
      </div>
      <small className="profileScope">
        {career && "NBA coverage · "}
        {seasonDashes(
          describeScope(result.request, result.identities, identified),
        )
          .replace(/ · All (players|teams)(?= · |$)/, "")
          .replace(/ · (Highest|Lowest) first$/, "")
          .replace(/Min\. (\d+) games per (player|team)/, "Min. $1 GP")}
      </small>
      <div className="profileNumbers">
        {cols[0].metric !== "games" &&
          (!!result.request.analysis ||
            result.request.calculation !== "count") && (
            <div>
              <small>GP</small>
              {row.sample.performances}
            </div>
          )}
        {cols.slice(0, 3).map((col, i) => (
          <div key={col.key} className={i === 0 ? "primaryStat" : ""}>
            <small>{col.title}</small>
            {col.show(row)}
          </div>
        ))}
      </div>
    </>
  );
}

export function PlayerBars({
  edit,
  games,
  metric,
  threshold,
  limit,
  count,
  full,
  result,
}: {
  games: Game[];
  metric: string;
  threshold: number;
  limit: (value: number) => void;
  count: number;
  edit: () => void;
  full: boolean;
  result: GameResult;
}) {
  // This plot only receives complete numeric game samples. A missing value
  // must never be shown as zero or silently excluded from the threshold.
  const values = games
    .slice()
    .sort(
      (a, b) =>
        a.game_date.localeCompare(b.game_date) ||
        a.game_id.localeCompare(b.game_id),
    );
  const chart = values.map((g) => gameValue(g, metric) as number);
  const high = Math.max(...chart, threshold, 1);
  const step =
    metric === "pts" || metric === "minutes"
      ? 5
      : metric === "reb" || metric === "ast"
        ? 2
        : 1;
  const center =
    Math.max(
      3,
      Math.round(chart.reduce((s, n) => s + n, 0) / chart.length / step),
    ) * step;
  const presets = Array.from({ length: 5 }, (_, i) => center + (i - 2) * step);
  const when = (g: Game) =>
    new Date(g.game_date + "T12:00").toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
    });
  const outcome = resultFilter(result.request);
  const title =
    (metricLabel(metric as Metric) || gameLabel(metric)) +
    " in each " +
    (outcome === "W" ? "win" : outcome === "L" ? "loss" : "game");
  return (
    <section className="profileSeries">
      <div className="spread">
        <h3>{title}</h3>
        <button type="button" className="seriesEdit" onClick={edit}>
          {count} of {games.length} with {threshold}+
        </button>
      </div>
      {full && (
        <div
          className="thresholdOptions"
          role="group"
          aria-label="Game threshold"
        >
          {presets.map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={n === threshold}
              onClick={() => limit(n)}
            >
              {n}+
            </button>
          ))}
        </div>
      )}
      <div
        className="profileBars"
        role="img"
        aria-label={
          title +
          ". " +
          count +
          " of " +
          games.length +
          " with " +
          threshold +
          " or more. Individual values are in Game log."
        }
      >
        {chart.map((v, i) => (
          <i
            key={values[i].game_id}
            title={values[i].game_date + " · " + v + " " + gameLabel(metric)}
            data-pass={v >= threshold}
            style={{ height: (v / high) * 100 + "%" }}
          />
        ))}
        <span style={{ bottom: (threshold / high) * 100 + "%" }}>
          <b>{threshold}</b>
        </span>
      </div>
      <div className="spread">
        <small>{when(values[0])}</small>
        <small>{when(values.at(-1)!)}</small>
      </div>
    </section>
  );
}

export function PlayerStats({
  item,
  cols,
  games,
  metric,
}: {
  item: SampleRow;
  cols: Column[];
  games?: Game[];
  metric: string;
}) {
  const { row, result } = item;
  const field = cols[0];
  const buckets = ["home", "away", "neutral"].flatMap((venue) => {
    if (
      !games ||
      games.length !== row.sample.performances ||
      result.request.analysis ||
      result.request.calculation !== "average" ||
      field.fraction ||
      field.percent ||
      !labels[metric] ||
      metric !== field.metric
    )
      return [];
    const values = games
      .filter((g) => g.venue === venue)
      .map((g) => gameValue(g, metric));
    if (
      !values.length ||
      !values.every((x): x is number => typeof x === "number")
    )
      return [];
    return [
      {
        venue,
        count: values.length,
        mean: values.reduce((sum, n) => sum + n, 0) / values.length,
      },
    ];
  });
  const seen = new Set(cols.map((c) => c.title));
  const groups = [
    {
      title: "Traditional",
      keys: [
        "pts",
        "reb",
        "ast",
        "minutes",
        "stl",
        "blk",
        "tov",
        "pf",
        "oreb",
        "dreb",
      ],
    },
    {
      title: "Shooting",
      keys: [
        "fg_pct",
        "fg3_pct",
        "ft_pct",
        "fgm",
        "fga",
        "fg3m",
        "fg3a",
        "ftm",
        "fta",
      ],
    },
    {
      title: "Advanced",
      keys: ["efg_pct", "ts_pct", "fta_rate", "plus_minus"],
    },
  ];
  return (
    <section className="profileStats">
      {buckets.length > 0 && (
        <>
          <h3>By location</h3>
          {buckets.map((b) => (
            <div className="spread" key={b.venue}>
              <span>{b.venue[0].toUpperCase() + b.venue.slice(1)}</span>
              <small>{plural(b.count, "game")}</small>
              <strong>
                {display(b.mean, metric)} {field.title}
              </strong>
            </div>
          ))}
        </>
      )}
      {cols.length > 3 && (
        <>
          <h3>More selected stats</h3>
          <div className="profileNumbers">
            {cols.slice(3).map((c) => (
              <div key={c.key} title={c.description}>
                <small>{c.title}</small>
                {c.show(row)}
              </div>
            ))}
          </div>
        </>
      )}
      {!groups.some((group) =>
        group.keys.some(
          (k) => !seen.has(labels[k]) && supportingAverage(row, k) != null,
        ),
      ) &&
        cols.length <= 3 &&
        !buckets.length && <p>No other verified statistics for this sample.</p>}
      {groups.map((group) => {
        const fields = group.keys.filter(
          (k) => !seen.has(labels[k]) && supportingAverage(row, k) != null,
        );
        return fields.length ? (
          <div key={group.title}>
            <h3>{group.title}</h3>
            <div className="profileNumbers">
              {fields.map((k) => (
                <div key={k}>
                  <small>{labels[k]}</small>
                  {display(supportingAverage(row, k), k)}
                </div>
              ))}
            </div>
          </div>
        ) : null;
      })}
    </section>
  );
}

export function PlayerComparison({
  item,
  cols: chosen,
  other,
}: {
  item: SampleRow;
  cols: Column[];
  other: ResultRow;
}) {
  const { row, result } = item;
  const cols = tableColumns(result, chosen, "Mine", [
    "pts",
    "reb",
    "ast",
    "minutes",
    "ts_pct",
    "fg3a",
  ]);
  return (
    <>
      <div className="profilePair">
        <Identity row={row} result={result} />
        <Identity
          row={other}
          result={result}
          alternate={!!club(row) && club(row) === club(other)}
        />
      </div>
      <table className="profileCompare">
        <thead>
          <tr>
            <th>{name(row)}</th>
            <th>Stat</th>
            <th>{name(other)}</th>
          </tr>
        </thead>
        <tbody>
          {!cols.some((c) => c.metric === "games") && (
            <tr>
              <td>{row.sample.performances}</td>
              <th scope="row">GP</th>
              <td>{other.sample.performances}</td>
            </tr>
          )}
          {cols.map((c, i) => (
            <tr key={c.key} data-featured={i === 0 || undefined}>
              <td>{c.show(row)}</td>
              <th title={c.description} scope="row">
                {c.title}
              </th>
              <td>{c.show(other)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

/** Only count box events here. Percentages and team records must retain
 * their own denominators, and partial game logs cannot establish a high. */
export function PlayerRecap({
  games,
  item,
  metric,
}: {
  games: Game[];
  item: SampleRow;
  metric: string;
}) {
  if (
    !games.length ||
    item.row.sample.performances !== games.length ||
    !["pts", "ast", "reb", "blk", "stl", "tov", "fg3m"].includes(metric)
  )
    return null;
  const values = [...games]
    .sort(
      (a, b) =>
        b.game_date.localeCompare(a.game_date) ||
        b.game_id.localeCompare(a.game_id),
    )
    .map((g) => gameValue(g, metric));
  if (
    !values.every(
      (v): v is number => typeof v === "number" && Number.isFinite(v),
    )
  )
    return null;
  const sum = (list: number[]) => list.reduce((total, n) => total + n, 0);
  return (
    <div className="profileRecap">
      <h3>
        In these {values.length} {values.length === 1 ? "game" : "games"}
      </h3>
      <div className="spread">
        Total{" "}
        <b>
          {sum(values).toLocaleString("en-US")} {gameLabel(metric)}
        </b>
      </div>
      <div className="spread">
        Game high{" "}
        <b>
          {Math.max(...values)} {gameLabel(metric)}
        </b>
      </div>
      {values.length > 10 && (
        <div className="spread">
          Last 10{" "}
          <b>
            {display(sum(values.slice(0, 10)) / 10, metric)} {labels[metric]}
          </b>
        </div>
      )}
    </div>
  );
}
