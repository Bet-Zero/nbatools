import { cardText } from "./cardText";
import {
  linePhrase,
  shot,
  shotPair,
  shotVolume,
  supportingStats,
  verifiedShots,
} from "./linePhrase";
import { SupportingStats } from "./SingleHero";
import { clubName, dateSpan } from "./gameScope";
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
function Values({
  row,
  columns,
  showInputs,
}: {
  row: ResultRow;
  columns: Column[];
  showInputs: boolean;
}) {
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
    <div
      className={"heroValue" + (value.length > 5 ? " wideValue" : "")}
      data-record={(columns.length === 1 && c.title === "W–L") || undefined}
    >
      {columns.length === 1 ? (
        <>
          <strong>{value}</strong> <span className="statUnit">{c.title}</span>
        </>
      ) : (
        <div
          className="measureList"
          data-count={columns.length}
          data-compact={compact || undefined}
        >
          {columns.map((col) => {
            const inputs = showInputs && shotPair(row, col);
            return (
              <span key={col.key} title={col.description}>
                <strong data-wide={col.show(row).length > 6 || undefined}>
                  {col.show(row)}
                </strong>{" "}
                {col.title}
                {inputs && (
                  <>
                    {" "}
                    <small title="Made / attempted">{inputs}</small>
                  </>
                )}
              </span>
            );
          })}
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
  if (c.fraction || c.percent)
    return metricLabel(c.metric as Metric).replace(/\s*%$/, " percentage");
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

function subject(plan: SplitPlan, short = false) {
  const name =
    plan.player ??
    (plan.request.subject === "team" ? "The team" : "The player");
  return plan.request.subject === "team"
    ? clubName(name).replace(/^the /, "The ")
    : short
      ? surname(name)
      : name;
}

const circumstance: Record<string, string> = {
  W: "in wins",
  L: "in losses",
  home: "at home",
  away: "on the road",
  neutral: "at neutral sites",
  starter: "as a starter",
  bench: "off the bench",
};

// Describe the measured gap only. If there is none, the two labelled
// lines can still supply a sentence about who played in which games.
function Explanation({ plan, column }: { plan: SplitPlan; column: Column }) {
  const { gap, outcome, name, request: q, purpose, primary, dimension } = plan;
  const who = subject(plan, true);
  const directed = purpose === "difference";
  if (!gap) {
    const counts = primary.map(({ row, label }) => {
      const n = row.sample.performances;
      if (!dimension)
        return sampleCount(n, outcome) + " " + row.group?.presence + " " + name;
      if (dimension === "outcome") return sampleCount(n, label.toLowerCase());
      const setting = circumstance[String(row.group?.[dimension])];
      return sampleCount(n, outcome) + " " + (setting ?? label);
    });
    const both = primary.length === 2 && !dimension;
    const [a, b] = primary;
    if (directed)
      return (
        <p>
          There isn’t a verified difference for {who} {plan.first} {name}.
        </p>
      );
    if (both && q.calculation === "record")
      return (
        <p>
          {who} went <b>{column.show(a.row)}</b> with {name} and{" "}
          <b>{column.show(b.row)}</b> without him.
        </p>
      );
    if (both) counts[1] = b.row.sample.performances + " without him";
    return (
      <p>
        {who} played in {cardText(new Intl.ListFormat("en").format(counts))}.
      </p>
    );
  }
  const metric = metricName(column).toLowerCase();
  const amount = (gap.small ? "less than " : "") + gap.value;
  const fewer = directed && gap.delta < 0;
  const higher = primary[gap.delta < 0 ? 1 : 0];
  const ending = dimension ? (
    circumstance[String(higher.row.group?.[dimension])]
  ) : (
    <>
      {directed ? plan.first : gap.delta < 0 ? "without" : "with"}{" "}
      <span className="playerName">{name}</span>
    </>
  );
  const scope = outcome === "games" ? "" : "In " + outcome + ", ";
  const label =
    scope && q.subject === "team" ? who?.replace(/^The /, "the ") : who;
  return (
    <p className="compareExplanation">
      {scope}
      {gap.delta === 0 ? (
        <>
          {label} had <b>the same {metric}</b> in both samples.
        </>
      ) : gap.rate || isScore(column) ? (
        <>
          {label}’s {metric} was{" "}
          <b>
            {amount}
            {gap.rate ? " percentage\u00a0points" : ""}{" "}
            {fewer ? "lower" : "higher"}
          </b>{" "}
          {ending}.
        </>
      ) : (
        <>
          {label} {column.title.startsWith("Total ") ? "recorded" : "averaged"}{" "}
          <b>
            {amount} {fewer ? "fewer" : "more"} {metric.replace(/^total /, "")}
          </b>{" "}
          {ending}
          {gap.rounding ? ", using unrounded averages" : ""}.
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
  const {
    name,
    outcome,
    selected,
    requested: [c],
  } = plan;
  const { row } = plan.primary[0];
  const line =
    plan.primary[0].result.complete !== false &&
    linePhrase(row, featured(plan.requested, false));
  const describe = plan.requested.length === 1 && Number.isFinite(c.get(row));
  const shotType = c.fraction && shot[c.metric];
  const record = c.title === "W–L";
  const total = c.title.startsWith("Total ");
  const verb = record
    ? "went"
    : shotType
      ? "shot"
      : total
        ? "totaled"
        : c.fraction || c.percent
          ? "posted"
          : "averaged";
  const unit =
    record || shotType
      ? ""
      : " " +
        (c.fraction || c.percent || isScore(c)
          ? c.title
          : metricName(c)
              .replace(/^Total /, "")
              .replace(/ per game$/, "")
              .toLowerCase());
  return (
    <p>
      <span className="playerName">{subject(plan)}</span>{" "}
      {line ? (
        <>
          {line.verb} <b>{cardText(line.figure)}</b> in
        </>
      ) : describe ? (
        <>
          {verb} <b>{cardText(c.show(row) + unit)}</b>
          {shotType && " " + shotType} in
        </>
      ) : (
        "played in"
      )}{" "}
      {cardText(sampleCount(row.sample.performances, outcome))}{" "}
      {plan.unlisted ? "without" : selected}{" "}
      <span className="playerName">{name}</span> during the{" "}
      {cardText(plan.competition)}.
    </p>
  );
}

function Difference({ plan, classic }: { plan: SplitPlan; classic: boolean }) {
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
      <h4 className="direction">
        {(gap?.rate || !gap || !gap.delta) && (
          <span className="diffMeasure">{c.title} difference</span>
        )}
        {plan.outcome !== "games" && <span>{plan.outcome} · </span>}{" "}
        <span>
          {first === "with" ? "With" : "Without"} {classic ? plan.last : name}
        </span>{" "}
        <span>vs. {other} him</span>
      </h4>
      <div className="heroValue">
        {gap ? (
          <>
            <strong>{gap.signed}</strong>{" "}
            {gap.delta !== 0 && (
              <span className="directionUnit">{gap.unit}</span>
            )}
          </>
        ) : (
          <b>Difference unavailable</b>
        )}
      </div>
      {!classic && (
        <div className="contextCount">
          {!gap
            ? "Two verified samples and a measured difference are required."
            : !gap.delta
              ? "Equal " + metricName(c).toLowerCase()
              : gap.rounding
                ? "From unrounded averages"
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
                      .replace(/^total /, "")
                      .replace(/per game$/, "per\u00a0game") +
                    " " +
                    first +
                    " " +
                    plan.last}
        </div>
      )}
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
  const observed = primary[0].result.complete === false;
  const bars = card === "Comparison" && !one && primary.length > 1 && !observed;
  const minimal = card === "Minimal";
  const classic = card === "Classic";
  const columns = featured(plan.requested, !one, minimal);
  const showLine = one && !observed && !minimal && !!q.analysis;
  const remaining = showLine
    ? supportingStats(primary[0].row, plan.requested.slice(columns.length))
    : undefined;
  const team = sampleTeam(primary);
  const season = artSeason(q);
  const samples = primary.map((s) => {
    const { row } = s;
    const label = plan.unlisted ? "Without the selected player" : s.label;
    const count = sampleCount(row.sample.performances, outcome);
    const overall =
      one && !observed && !minimal && shotVolume(row, columns)?.overall;
    const range = dateSpan(row.sample.start_date, row.sample.end_date);
    const [c] = columns;
    const attempts = row.rate_inputs?.[
      c.key as keyof typeof row.rate_inputs
    ] ?? [row.sample.numerator, row.sample.denominator];
    const shooting =
      one &&
      columns.length === 1 &&
      c.fraction &&
      shot[c.metric] &&
      attempts[0] != null &&
      attempts[1] != null &&
      (observed || c.get(row) == null || verifiedShots(attempts, c.get(row)));
    return (
      <div key={label} className={minimal ? "minimalSample" : "headlineSample"}>
        {one && classic ? (
          <h4>
            {[
              plan.unlisted ? "All eligible games" : label,
              outcome !== "games" && outcome,
            ]
              .filter(Boolean)
              .join(" · ")}
          </h4>
        ) : (
          <div className="contextCondition">
            {minimal || !one ? label : condition(label, plan)}
            {plan.unlisted ? <br /> : delta ? " " : " · "}
            <span className="sampleSize">{count}</span>
          </div>
        )}
        <Values row={row} columns={columns} showInputs={showLine && !overall} />
        {overall && <span className="contextCount">{cardText(overall)}</span>}
        {shooting && !minimal && (
          <span className="contextCount">
            {attempts[0]} of {attempts[1]}
          </span>
        )}
        {card === "Context" && (
          <div className="contextCount">
            {q.calculation === "record"
              ? display(row.value, "win_pct") + " wins"
              : cardText(range)}
          </div>
        )}
      </div>
    );
  });
  return (
    <>
      <div className="hero" data-side={purpose}>
        {q.subject === "team" && team && (
          <div className="matchArt singleClub" aria-hidden="true">
            <Art team={team} season={season} large />
          </div>
        )}
        <HeroArt
          name={player}
          person={primary[0].row.player_id}
          team={team}
          season={season}
        />
        <h2>
          {team && <Art team={team} season={season} label={team} />}
          {player}
        </h2>
        {observed && <h4>Verified games only</h4>}
        {delta ? (
          <Difference plan={plan} classic={classic} />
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
      {(one || (plan.unlisted && !delta)) && classic && (
        <Sentence plan={plan} />
      )}
      <SupportingStats items={remaining} />
      {!one &&
        (!plan.unlisted || delta) &&
        (classic || (purpose === "compare" && !minimal && !!plan.gap)) && (
          <Explanation plan={plan} column={columns[0]} />
        )}
    </>
  );
}
