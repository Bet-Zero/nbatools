import { artSeason } from "../../lib/artwork";
import type { Metric, ResultRow } from "../../api/search";
import { metricLabel } from "../../lib/search";
import type { Column } from "./boardColumns";
import Art, { HeroArt } from "./Art";
import { sampleTeam } from "./artwork";
import {
  sampleCount,
  competition,
  display,
  splitDimension,
  type splitInfo,
  surname,
} from "./split";
import type { SampleRow } from "./logs";
import "./splitHeadline.css";

type Info = ReturnType<typeof splitInfo>;
type Props = { info: Info; columns: Column[]; card: string };

function condition(label: string, info: Info) {
  return info.last && label.endsWith(" " + info.last)
    ? label.slice(0, -info.last.length) + info.name
    : label;
}
function where(label: string) {
  if (label.startsWith("With")) return "w" + label.slice(1);
  switch (label) {
    case "Home":
      return "at home";
    case "Away":
      return "on the road";
    case "Starter":
      return "as a starter";
    case "Bench":
      return "off the bench";
    default:
      return "in " + label.toLowerCase();
  }
}

function Values({ row, columns }: { row: ResultRow; columns: Column[] }) {
  const [c] = columns;
  const value = c.show(row);
  const pair = columns.length === 2;
  const compact =
    (pair || columns.length === 3) &&
    columns.every(
      (col) =>
        col.show(row).length <= (pair ? 5 : 4) &&
        col.title.length <= (pair ? 10 : 5),
    );
  return (
    <div className={"heroValue" + (value.length > 5 ? " wideValue" : "")}>
      {columns.length === 1 ? (
        <>
          <strong>{value}</strong> {c.title}
        </>
      ) : (
        <div
          className="measureList"
          data-count={columns.length}
          data-compact={compact || undefined}
        >
          {columns.map((col) => (
            <span key={col.key} title={col.description}>
              <strong data-wide={col.show(row).length > 6 || undefined}>
                {col.show(row)}
              </strong>{" "}
              {col.title}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function metricName(c: Column) {
  if (c.title === "W–L" || c.metric === "win_pct") return "Win percentage";
  if (c.metric === "fta_rate") return "Free throw attempt rate";
  if (c.title.startsWith("Total "))
    return "Total " + metricLabel(c.metric as Metric).toLowerCase();
  return metricLabel(c.metric as Metric) + (c.fraction ? "" : " per game");
}

/** Never infer a gap from the two rounded labels or compare a missing value to zero. */
function difference(info: Info, c: Column) {
  const { rows } = info;
  if (rows.length !== 2) return;
  const delta = rows[0].result.differences?.[c.key];
  if (delta == null || !Number.isFinite(delta)) return;
  const winner = rows[delta < 0 ? 1 : 0].label;
  const other = rows[delta < 0 ? 0 : 1].label;
  const digits = c.title === "PPG" ? 1 : 2;
  const amount = Math.abs(delta) * (c.fraction ? 100 : 1);
  const small = amount > 0 && amount < 0.5 * 10 ** -digits;
  const value = small
    ? (10 ** -digits).toFixed(digits)
    : c.title.startsWith("Total ") && Number.isInteger(amount)
      ? String(amount)
      : amount.toFixed(digits);
  const unit = c.fraction ? "percentage points" : c.title;
  return { delta, winner, other, value, small, unit };
}

function Difference({ info, columns }: { info: Info; columns: Column[] }) {
  const gaps = columns.map((c) => {
    const d = difference(info, c);
    if (!d) return null;
    return (
      <b key={c.key}>
        {columns.length > 1 && c.fraction && c.title + " · "}
        {d.delta === 0
          ? "Equal " +
            (c.fraction
              ? columns.length > 1
                ? "rates"
                : c.title === "W–L"
                  ? "win percentages"
                  : c.title
              : c.title)
          : (d.small ? "<" : "+") +
            d.value +
            " " +
            d.unit +
            " " +
            where(d.winner)}
      </b>
    );
  });
  return gaps.some(Boolean) ? (
    <div className="differenceBand" data-card-content="">
      <span>Difference{info.outcome !== "games" && " in " + info.outcome}</span>
      <div>{gaps}</div>
    </div>
  ) : null;
}

function Explanation({ info, column: c }: { info: Info; column: Column }) {
  const d = difference(info, c);
  if (!d) return null;
  const team = info.rows[0].result.request.subject === "team";
  const who = team ? info.player : surname(info.player);
  const metric = metricName(c).toLowerCase();
  const scope = info.outcome === "games" ? "" : `In ${info.outcome}, `;
  if (!d.delta)
    return (
      <p className="compareExplanation">
        {scope}
        {who} had <b>the same {metric}</b> in both samples.
      </p>
    );
  const fixed = (d.small ? "less than " : "") + d.value;
  const ahead = where(condition(d.winner, info));
  const behind = info.last
    ? d.other.startsWith("With ")
      ? "with him"
      : "without him"
    : where(d.other);
  return (
    <p className="compareExplanation">
      {scope}
      {c.fraction ? (
        <>
          {scope ? metric : metricName(c)} was{" "}
          <b>{fixed} percentage points higher</b> {ahead}
        </>
      ) : (
        <>
          {who} {metric.startsWith("total ") ? "recorded" : "averaged"}{" "}
          <b>
            {fixed} more{" "}
            {c.title === "PPG" && !d.small
              ? c.title
              : metric.replace(/^total /, "")}
          </b>{" "}
          {ahead}
        </>
      )}{" "}
      than {behind}.
    </p>
  );
}

function Bars({
  info,
  column: c,
  showTitle,
}: {
  info: Info;
  column: Column;
  showTitle: boolean;
}) {
  const record = c.title === "W–L";
  const values = info.rows.map((s) => c.get(s.row));
  const measured = values.filter((n): n is number => typeof n === "number");
  if (!measured.length) return null;
  const low = Math.min(0, ...measured),
    high = Math.max(0, ...measured);
  const range = high - low;
  const percent = (v: number) => (range ? (100 * v) / range + "%" : "0%");
  const title = metricName(c);
  return (
    <div className="comparisonMetric" role="group" aria-label={title}>
      {showTitle && <h3>{title}</h3>}
      {info.rows.map(({ row, label }, i) => {
        const v = values[i];
        return (
          <div className="comparisonSample" key={label}>
            <div>
              <span>
                {label}{" "}
                <small>
                  · {sampleCount(row.sample.performances, info.outcome)}
                  {record && " · " + c.show(row)}
                </small>
              </span>{" "}
              <b>{record ? display(v, "win_pct") : c.show(row)}</b>
            </div>
            {v != null && (
              <span className="barTrack" aria-hidden="true">
                {low < 0 && <i style={{ left: percent(-low) }} />}
                <span
                  style={{
                    marginLeft: percent(Math.min(0, v) - low),
                    width: percent(Math.abs(v)),
                  }}
                />
              </span>
            )}
          </div>
        );
      })}
      {low < 0 && (
        <small>
          Common scale {low.toFixed(2)} to {high.toFixed(2)} · zero marked
        </small>
      )}
    </div>
  );
}

function Sentence({ info, columns }: Pick<Props, "info" | "columns">) {
  const { rows, player, name, outcome } = info;
  const {
    result: { request: q },
    row,
  } = rows[0];
  const count = (s: SampleRow) =>
    sampleCount(s.row.sample.performances, outcome);
  const [c] = columns;
  const by = splitDimension(q);
  if (by)
    return (
      <p>
        {player} ·{" "}
        {sampleCount(
          rows.reduce((n, s) => n + s.row.sample.performances, 0),
          outcome,
        )}{" "}
        by {by} during the {competition(q)}.
      </p>
    );
  if (q.split_by_player)
    return (
      <p>
        {player} ·{" "}
        {rows
          .map((s) => count(s) + " " + where(condition(s.label, info)))
          .join(" and ")}{" "}
        during the {competition(q)}.
      </p>
    );
  // Use a single verb only when every requested measure has that meaning.
  // For mixed lines, state each basis explicitly.
  if (
    columns.length > 1 &&
    columns.length <= 3 &&
    columns.every(
      (col) =>
        /^(avg|total)_/.test(col.key) &&
        metricLabel(col.metric as Metric) &&
        Number.isFinite(col.get(row)),
    )
  ) {
    const averages = columns.every((col) => col.key.startsWith("avg_"));
    const stats = columns.map((col) => {
      const label = averages
        ? metricLabel(col.metric as Metric)
        : metricName(col);
      return col.show(row) + " " + label.toLowerCase();
    });
    return (
      <p>
        {player} {averages ? "averaged" : "recorded"}{" "}
        <b>{new Intl.ListFormat("en").format(stats)}</b> in {count(rows[0])}{" "}
        {info.selected} {name} during the {competition(q)}.
      </p>
    );
  }
  const record = q.calculation === "record",
    total = q.calculation === "total";
  return (
    <p>
      {columns.length > 1 ? (
        player + " ·"
      ) : (
        <>
          {player}{" "}
          {record
            ? "went"
            : total
              ? "totaled"
              : q.calculation === "rate"
                ? "posted"
                : "averaged"}{" "}
          <b>
            {c.show(row)}{" "}
            {record
              ? "(" + display(row.value, "win_pct") + ")"
              : c.title.replace(/^Total /, "")}
          </b>{" "}
          in
        </>
      )}{" "}
      {count(rows[0])} {info.selected} {name} during the {competition(q)}.
    </p>
  );
}

export default function SplitHeadline({ info, columns, card }: Props) {
  const { player, rows, outcome } = info;
  const first = rows[0],
    q = first.result.request,
    record = q.calculation === "record";
  const compared = !!(splitDimension(q) || q.split_by_player);
  const shown = compared ? rows : [first];
  const count = (s: SampleRow) =>
    sampleCount(s.row.sample.performances, outcome);
  const summary = (s: SampleRow) =>
    count(s) +
    (record ? " · " + display(s.row.value, "win_pct") + " wins" : "");
  const team = sampleTeam(rows);
  const season = rows.every((r) => artSeason(r.result.request) === artSeason(q))
    ? artSeason(q)
    : undefined;
  const heading = (
    <>
      <HeroArt
        name={player}
        person={first.row.player_id}
        team={team}
        season={season}
      />
      <h2>
        {(card === "Classic" || card === "Context") && (
          <Art team={team} season={season} />
        )}
        {player}
      </h2>
    </>
  );
  if (card === "Context")
    return (
      <>
        <div className="hero">
          {heading}
          <div className="contextCondition">{condition(first.label, info)}</div>
          <Values row={first.row} columns={columns} />
          <div className="contextCount">{summary(first)}</div>
        </div>
        {rows.slice(1).map((s) => (
          <div key={s.label} className="contextOther" data-card-content="">
            <div>
              {condition(s.label, info)}
              <small>{summary(s)}</small>
            </div>
            <Values row={s.row} columns={columns} />
          </div>
        ))}
        <Difference info={info} columns={columns} />
      </>
    );
  if (card === "Comparison")
    return (
      <>
        <div className="hero">
          {heading}
          <div className="compareMetricName">
            {columns.length === 1
              ? metricName(columns[0])
              : "By " + (splitDimension(q) ?? "teammate availability")}{" "}
            · {q.season.replace("-", "–")}
          </div>
        </div>
        <div className="comparisonBars" data-card-content="">
          {columns.map((c) => (
            <Bars
              key={c.key}
              info={info}
              column={c}
              showTitle={columns.length > 1}
            />
          ))}
        </div>
        {columns.length > 1 ? (
          <Difference info={info} columns={columns} />
        ) : (
          <Explanation info={info} column={columns[0]} />
        )}
      </>
    );
  if (card === "Minimal")
    return (
      <div className="hero">
        {heading}
        {shown.map((s) => (
          <div key={s.label} className="minimalSample">
            <Values row={s.row} columns={columns} />
            <div>
              {s.label} · {summary(s)}
            </div>
          </div>
        ))}
      </div>
    );
  return (
    <>
      <div className="hero">
        {heading}
        <h4>
          {info.selected} {info.name}
          {outcome !== "games" ? " · " + outcome : ""}
        </h4>
        {shown.map((s) => (
          <div key={s.label}>
            <Values row={s.row} columns={columns} />
            {compared && (
              <small>
                {s.label} · {summary(s)}
              </small>
            )}
          </div>
        ))}
      </div>
      <Sentence info={info} columns={columns} />
      {compared && <Difference info={info} columns={columns} />}
    </>
  );
}
