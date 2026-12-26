import { artSeason } from "../../lib/artwork";
import type { Metric, ResultRow } from "../../api/search";
import { metricLabel } from "../../lib/search";
import type { Column } from "./boardColumns";
import Art, { HeroArt } from "./Art";
import { sampleTeam } from "./artwork";
import { sampleCount, display, surname } from "./split";
import { featured, type SplitPlan } from "./presentation";
import "./splitHeadline.css";

function condition(label: string, info: SplitPlan) {
  return info.last && label.endsWith(" " + info.last)
    ? label.slice(0, -info.last.length) + info.name
    : label;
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

function isScore(c: Column) {
  return c.metric === "game_score" || c.metric === "plus_minus";
}
function metricName(c: Column) {
  if (c.title === "W–L" || c.metric === "win_pct") return "Win percentage";
  if (c.metric === "fta_rate") return "Free throw attempt rate";
  if (isScore(c))
    return (
      (c.title.startsWith("Total ") ? "Total " : "Average ") +
      metricLabel(c.metric as Metric)
    );
  if (c.title.startsWith("Total "))
    return "Total " + metricLabel(c.metric as Metric).toLowerCase();
  return (
    metricLabel(c.metric as Metric) +
    (c.percent || c.fraction ? "" : " per game")
  );
}

function Explanation({ plan, column }: { plan: SplitPlan; column: Column }) {
  const { gap, outcome, player, name, request: q } = plan;
  if (!gap) return null;
  const who = q.subject === "team" ? player : surname(player);
  const metric = metricName(column).toLowerCase();
  const amount = (gap.small ? "less than " : "") + gap.value;
  const higher = plan.primary[gap.delta < 0 ? 1 : 0];
  const dimension = plan.dimension;
  const ending = dimension
    ? (
        {
          W: "in wins",
          L: "in losses",
          home: "at home",
          away: "on the road",
          neutral: "at neutral sites",
          starter: "as a starter",
          bench: "off the bench",
        } as Record<string, string>
      )[String(higher.row.group?.[dimension])]
    : (gap.delta < 0 ? "without " : "with ") + name;
  const scope = outcome === "games" ? "" : "In " + outcome + ", ";
  return (
    <p className="compareExplanation">
      {scope}
      {gap.delta === 0 ? (
        <>
          {who} had <b>the same {metric}</b> in both samples.
        </>
      ) : gap.rate || isScore(column) ? (
        <>
          {who}’s {metric} was{" "}
          <b>
            {amount}
            {gap.rate ? " percentage points" : ""} higher
          </b>{" "}
          {ending}.
        </>
      ) : (
        <>
          {who} {q.calculation === "total" ? "recorded" : "averaged"}{" "}
          <b>
            {amount} more {metric.replace(/^total /, "")}
          </b>{" "}
          {ending}.
        </>
      )}
    </p>
  );
}

function Bars({
  info,
  column: c,
  showTitle,
}: {
  info: SplitPlan;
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

function Sentence({ plan }: { plan: SplitPlan }) {
  const { player, name, outcome, selected, requested, request: q } = plan;
  const { row } = plan.primary[0];
  const [c] = requested;
  const describe = requested.length === 1 && Number.isFinite(c.get(row));
  const verb =
    q.calculation === "record"
      ? "went"
      : q.calculation === "total"
        ? "totaled"
        : q.calculation === "rate"
          ? "posted"
          : "averaged";
  return (
    <p>
      {player}{" "}
      {describe ? (
        <>
          {verb}{" "}
          <b>
            {c.show(row)}
            {q.calculation !== "record" &&
              " " +
                (c.title === "PPG" ? "points" : c.title.replace(/^Total /, ""))}
          </b>{" "}
          in
        </>
      ) : (
        "·"
      )}{" "}
      {sampleCount(row.sample.performances, outcome)} {selected} {name} during
      the {plan.competition}.
    </p>
  );
}

function Difference({ plan }: { plan: SplitPlan }) {
  const {
    gap,
    first,
    name,
    requested: [c],
  } = plan;
  const other = first === "with" ? "without" : "with";
  const fewer = gap && gap.delta < 0;
  return (
    <>
      <div className="contextCondition">
        {first === "with" ? "With" : "Without"} {name} vs. {other}
      </div>
      <div className="heroValue">
        {gap ? (
          <>
            <strong>{gap.signed}</strong> {gap.delta !== 0 && gap.unit}
          </>
        ) : (
          <b>Difference unavailable</b>
        )}
      </div>
      <div className="contextCount">
        {!gap
          ? "Two verified samples and a measured difference are required."
          : !gap.delta
            ? "Equal " + metricName(c).toLowerCase()
            : gap.rate || isScore(c)
              ? (isScore(c) ? metricName(c) : c.title) +
                (fewer ? " lower" : " higher") +
                " " +
                first +
                " " +
                plan.last
              : (fewer ? "Fewer " : "More ") +
                metricName(c)
                  .toLowerCase()
                  .replace(/^total /, "") +
                " " +
                first +
                " " +
                plan.last}
      </div>
    </>
  );
}

export default function SplitHeadline({
  plan,
  card,
}: {
  plan: SplitPlan;
  card: string;
}) {
  const { player, primary, request: q, purpose, outcome } = plan;
  const one = purpose === "single";
  const delta = purpose === "difference";
  const bars = card === "Comparison" && !one && primary.length > 1;
  const minimal = card === "Minimal";
  const columns = featured(plan.requested, !one, minimal);
  const team = sampleTeam(primary);
  const season = artSeason(q);
  const samples = primary.map((s) => {
    const { row, label } = s;
    const count = sampleCount(row.sample.performances, outcome);
    const range =
      row.sample.start_date && row.sample.end_date
        ? [row.sample.start_date, row.sample.end_date]
            .filter((d, i, a) => a.indexOf(d) === i)
            .join(" – ")
        : "";
    return (
      <div key={label} className={minimal ? "minimalSample" : "headlineSample"}>
        <div className="contextCondition">
          {minimal || !one ? label : condition(label, plan)}
          {(!one || card !== "Classic") && (
            <>
              {" "}
              · <span className="sampleSize">{count}</span>
            </>
          )}
        </div>
        <Values row={row} columns={columns} />
        {card === "Context" && (
          <div className="contextCount">
            {q.calculation === "record"
              ? display(row.value, "win_pct") + " wins"
              : range}
          </div>
        )}
      </div>
    );
  });
  return (
    <>
      <div className="hero">
        <HeroArt
          name={player}
          person={primary[0].row.player_id}
          team={team}
          season={season}
        />
        <h2>
          {(card === "Classic" || card === "Context") && (
            <Art team={team} season={season} />
          )}
          {player}
        </h2>
        {delta ? (
          <Difference plan={plan} />
        ) : bars ? (
          <div className="compareMetricName">
            {columns.length === 1
              ? metricName(columns[0])
              : "By " + (plan.dimension ?? "teammate availability")}
          </div>
        ) : (
          samples
        )}
      </div>
      {bars ? (
        <div className="comparisonBars" data-card-content="">
          {columns.map((c) => (
            <Bars
              key={c.key}
              info={plan}
              column={c}
              showTitle={columns.length > 1}
            />
          ))}
        </div>
      ) : (
        delta && (
          <div className="splitSupport" data-card-content="">
            {samples}
          </div>
        )
      )}
      {one && card === "Classic" && <Sentence plan={plan} />}
      {purpose === "compare" && !minimal && (
        <Explanation plan={plan} column={columns[0]} />
      )}
    </>
  );
}
