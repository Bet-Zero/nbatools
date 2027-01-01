import { shotCounts } from "../../lib/resultDisplay";
import { creditNoun } from "../../api/metricTerms";
import CardNotes from "./CardNotes";
import EvidenceConflict from "./EvidenceConflict";
import { countedSample } from "./gameScope";
import { ComparisonScale } from "./ComparisonScale";
import SingleAnswer from "./SingleAnswer";
import { creditLabel } from "./outcome";
import { barDomain, scaleValue } from "../../lib/quantities";
import type { Answer, Sample } from "./answer";
import { Margins, Rounding } from "./BoardDifference";
import { scopeParts, qualifyFirst } from "./answerScope";
import {
  splitLabel,
  missingSide,
  circumstance,
  splitSentence,
} from "./answerSplit";
import { cardText } from "./cardText";
import {
  shot,
  spokenCredit,
  shotLine,
  sampleBasis,
  attemptsLabel,
  verifiedShots,
} from "./linePhrase";
import { FeaturedCount, SupportingStats } from "./SingleHero";
import { clubName, dateSpan } from "./gameScope";
import type { Metric } from "../../api/search";
import { metricLabel } from "../../lib/search";
import type { Column } from "./boardColumns";
import Art, { HeroArt } from "./Art";
import { sharedArt } from "./artwork";
import { sampleCount, sampleUnit, display, surname } from "./split";
import { featured, type SplitPlan } from "./presentation";
import "./splitHeadline.css";

function condition(label: string, info: SplitPlan) {
  return info.last && label.endsWith(" " + info.last)
    ? label.slice(0, -info.last.length) + info.name
    : label;
}
function Figures({
  columns,
}: {
  columns: {
    key: string;
    value: string;
    title: string;
    description?: string;
    record?: boolean;
    inputs?: string | false | null;
  }[];
}) {
  const [c] = columns;
  const value = c.value;
  const pair = columns.length === 2;
  const compact =
    (pair || columns.length === 3) &&
    columns.every(
      (col) =>
        col.value.length <= (pair ? 5 : 4) &&
        col.title.length <= (pair ? 10 : 5),
    );
  return (
    <div
      className={"heroValue" + (value.length > 5 ? " wideValue" : "")}
      data-record={(columns.length === 1 && c.record) || undefined}
    >
      {columns.length === 1 ? (
        <>
          <strong>{value}</strong> <span className="statUnit">{c.title}</span>
        </>
      ) : (
        <div
          className="measureList"
          data-count={columns.length}
          data-shots={columns.every((col) => col.inputs) || undefined}
          data-compact={compact || undefined}
        >
          {columns.map((col) => {
            const inputs = col.inputs;
            return (
              <span key={col.key} title={col.description}>
                <strong data-wide={col.value.length > 6 || undefined}>
                  {col.value}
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
  if (c.basis === "count") return c.title;
  if (c.basis === "record" || c.metric === "win_pct") return "Win percentage";
  if (c.metric === "fta_rate") return "Free throw attempt rate";
  if (c.fraction || c.percent)
    return metricLabel(c.metric as Metric).replace(/\s*%$/, " percentage");
  if (isScore(c))
    return (
      (c.basis === "total" ? "Total " : "Average ") +
      metricLabel(c.metric as Metric)
    );
  if (c.basis === "total")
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
    if (q.calculation === "wins" || q.calculation === "losses") {
      const stat = q.calculation;
      const parts = primary.map(
        ({ sample, row }, i) =>
          sampleCount(sample.values[column.key].raw!, stat) +
          (outcome.endsWith(stat)
            ? ""
            : " in " + sampleCount(row.sample.performances, outcome)) +
          " " +
          row.group!.presence +
          " " +
          (i ? "him" : name),
      );
      return (
        <p>
          {who} had {cardText(new Intl.ListFormat("en").format(parts))}.
        </p>
      );
    }
    if (both && q.calculation === "record")
      return (
        <p>
          {who} went <b>{a.sample.values[column.key].text}</b> with {name} and{" "}
          <b>{b.sample.values[column.key].text}</b> without him.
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
  const together = plan.spokenSample;
  const spoken = together?.suffix
    ? outcome === "games" && together.suffix.startsWith("against ")
      ? together.suffix
      : "in " + together.phrase
    : outcome !== "games"
      ? "in " + outcome
      : "";
  const scope = spoken
    ? spoken.replace(/^./, (c) => c.toUpperCase()) + ", "
    : "";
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
          {label}
          {q.subject === "team" && label?.endsWith("s") ? "’" : "’s"} {metric}{" "}
          was{" "}
          <b>
            {amount}
            {gap.rate
              ? Number(amount) === 1
                ? " percentage\u00a0point"
                : " percentage\u00a0points"
              : ""}{" "}
            {fewer ? "lower" : "higher"}
          </b>{" "}
          {ending}.
        </>
      ) : (
        <>
          {label} {column.basis === "total" ? "recorded" : "averaged"}{" "}
          <b>
            {spokenCredit(amount)} {fewer ? "fewer" : "more"}{" "}
            {creditNoun(
              metric.replace(/^total /, "").replace(/ per game$/, ""),
              Number(amount),
            )}
            {metric.endsWith(" per game") && " per game"}
          </b>{" "}
          {ending}.
        </>
      )}
    </p>
  );
}

function splitStats(info: SplitPlan, columns: Column[]) {
  return info.answer.measures.filter((m) =>
    columns.some((c) => m.key === c.key),
  );
}
function splitShots(info: SplitPlan, x: Sample, columns: Column[]) {
  if (!x?.certain) return;
  const stats = splitStats(info, columns);
  return stats.length ? sampleBasis(x, stats) : undefined;
}
function countIsSample({ request: q, outcome }: SplitPlan) {
  return (
    q.calculation === "count" ||
    ((q.calculation === "wins" || q.calculation === "losses") &&
      outcome.endsWith(q.calculation))
  );
}
// A count needs its exposure, especially when the two samples are
// very different sizes. Keep the original counts on the bar scale.
function countLabel(plan: SplitPlan, label: string) {
  return ["count", "wins", "losses"].includes(plan.request.calculation)
    ? condition(label, plan)
    : label;
}
function resultUnit(
  plan: SplitPlan,
  raw: number | null | undefined,
  games: number,
) {
  const stat = plan.request.calculation;
  if (
    (stat !== "wins" && stat !== "losses") ||
    raw == null ||
    countIsSample(plan)
  )
    return;
  return sampleUnit(raw, stat) + " in " + sampleCount(games, plan.outcome);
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
  const record = c.basis === "record";
  return (
    <SampleBars
      title={metricName(c)}
      basis={c.basis}
      showTitle={showTitle}
      rows={info.primary.map(({ row, label, sample }) => {
        const v = sample.values[c.key];
        const unit = resultUnit(info, v.raw, row.sample.performances);
        return {
          label: countLabel(info, label),
          count: [
            !unit &&
              !countIsSample(info) &&
              sampleCount(row.sample.performances, info.outcome),
            record && v.text,
          ]
            .filter(Boolean)
            .join(" · "),
          support: record ? undefined : splitShots(info, sample, [c]),
          value: v.raw,
          text: record ? display(v.raw, "win_pct") : v.text,
          unit,
        };
      })}
    />
  );
}

export function SampleBars({
  basis,
  title,
  showTitle,
  rows,
}: {
  title: string;
  basis: import("../../lib/quantities").Basis;
  showTitle: boolean;
  rows: {
    label: string;
    count: string;
    unit?: string;
    support?: string;
    value: number | null | undefined;
    text: string;
  }[];
}) {
  const values = rows.map((r) => r.value);
  const measured = values.filter((n): n is number => typeof n === "number");
  if (!measured.length) return null;
  const domain = barDomain(measured, basis);
  const { low, high } = domain;
  return (
    <div className="comparisonMetric" role="group" aria-label={title}>
      {showTitle && <h3>{title}</h3>}
      {rows.map(({ label, count, support, text, unit }, i) => {
        const v = values[i];
        return (
          <div className="comparisonSample" key={label}>
            <div>
              <span>
                {cardText(label)}{" "}
                {count && <small className="barCount">· {count}</small>}
                {support && (
                  <small className="barBasis">{cardText(support)}</small>
                )}
              </span>{" "}
              <b>
                {text}
                {unit && (
                  <>
                    {" "}
                    <small>{cardText(unit)}</small>
                  </>
                )}
              </b>
            </div>
            {v != null && <ComparisonScale value={v} domain={domain} />}
          </div>
        );
      })}
      {low < 0 ? (
        <small>
          Common scale {scaleValue(low, basis)} to {scaleValue(high, basis)} ·
          zero marked
        </small>
      ) : ((basis === "fraction" || basis === "record") && high > 1) ||
        (basis === "percent" && high > 100) ? (
        <small>
          Common scale 0% to{" "}
          {basis === "percent" ? high + "%" : scaleValue(high, basis)}
        </small>
      ) : null}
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
  const { row, sample } = plan.primary[0];
  const line = plan.line;
  const v = sample.values[c.key];
  const describe = plan.requested.length === 1 && v.raw !== null;
  const shotType = c.fraction && shot[c.metric];
  const record = c.basis === "record";
  const total = c.basis === "total";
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
          {verb} <b>{cardText(v.text + unit)}</b>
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
            ? (plan.missing ??
              "Two verified samples and a measured difference are required.")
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
  scope = plan.constraints,
}: {
  plan: SplitPlan;
  scope?: string;
  card: string;
}) {
  if (plan.answer.layout === "conflict")
    return <EvidenceConflict answer={plan.answer} />;
  if (plan.direct)
    return (
      <>
        <SingleAnswer line={plan.direct} style={card} notices={plan.notes} />
        {plan.missing && <p>{plan.missing}</p>}
      </>
    );
  if (plan.answer.comparison === "dimension")
    return <DimensionHeadline answer={plan.answer} card={card} inline />;
  const { player, primary, request: q, purpose, outcome } = plan;
  const one = purpose === "single";
  const delta = purpose === "difference";
  const observed = primary[0].result.complete === false;
  const bars = card === "Comparison" && !one && primary.length > 1 && !observed;
  const minimal = card === "Minimal";
  const classic = card === "Classic";
  const columns = featured(plan.requested, !one, minimal);
  const showLine = one && !observed && !minimal && !!q.analysis;
  const remaining = showLine ? plan.supporting : undefined;
  const art = sharedArt(primary.map((x) => x.sample));
  const { team } = art;
  const stats = splitStats(plan, columns);
  const samples = primary.map((s) => {
    const { row, sample } = s;
    const label = plan.unlisted ? "Without the selected player" : s.label;
    const count = sampleCount(row.sample.performances, outcome);
    const overall = one && !minimal && plan.line?.overall;
    const range =
      q.start_date === row.sample.start_date &&
      q.end_date === row.sample.end_date
        ? ""
        : dateSpan(row.sample.start_date, row.sample.end_date);
    const [c] = columns;
    const v = sample.values[c.key],
      attempts = v.inputs;
    const unit = resultUnit(plan, v.raw, row.sample.performances);
    const shots =
      !one && !observed && stats.length === columns.length
        ? shotLine(sample, stats)
        : undefined;
    const support =
      !one &&
      !shots &&
      sample.certain &&
      stats.length > 0 &&
      sampleBasis(sample, stats);
    const shooting =
      one &&
      columns.length === 1 &&
      c.fraction &&
      shot[c.metric] &&
      attempts?.[0] != null &&
      attempts[1] != null &&
      (observed || v.raw == null || verifiedShots(attempts, v.raw));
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
            {minimal || !one ? countLabel(plan, label) : condition(label, plan)}
            {!unit && !countIsSample(plan) && (
              <>
                {plan.unlisted ? <br /> : delta ? " " : " · "}
                <span className="sampleSize">{count}</span>
              </>
            )}
          </div>
        )}
        <Figures
          columns={columns.map((col, i) => ({
            key: col.key,
            value: sample.values[col.key].text,
            title: countIsSample(plan)
              ? sampleUnit(row.sample.performances, outcome)
              : (unit ?? col.title),
            description: col.description,
            record: col.basis === "record",
            inputs:
              showLine && !overall
                ? attemptsLabel(sample, plan.answer.measures[i])
                : shots?.get(col.key),
          }))}
        />
        {overall && <span className="contextCount">{cardText(overall)}</span>}
        {support && <span className="contextCount">{cardText(support)}</span>}
        {shooting && (
          <span className="contextCount">
            {cardText(
              shotCounts(c.metric, String(attempts[0]), String(attempts[1])),
            )}
          </span>
        )}
        {card === "Context" &&
          q.calculation === "record" &&
          one &&
          !overall &&
          sample.record && (
            <div className="contextCount">{sample.record.percent} wins</div>
          )}
        {card === "Context" && (!unit || one) && range && (
          <div className="contextCount">{cardText(range)}</div>
        )}
      </div>
    );
  });
  return (
    <>
      {scope && <p className="note matchScope">{cardText(scope)}</p>}
      <div className="hero" data-side={purpose}>
        {q.subject === "team" && team && (
          <div className="matchArt singleClub" aria-hidden="true">
            <Art {...art} large />
          </div>
        )}
        <HeroArt name={player} {...art} />
        <h2>
          {team && <Art {...art} label={team} />}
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
      <FeaturedCount
        shown={columns.length + (remaining?.length ?? 0)}
        total={plan.requested.length}
      />
      {plan.missing && (!delta || classic) && <p>{plan.missing}</p>}
      {!one &&
      !plan.missing &&
      columns.length > 1 &&
      columns.every((c) => plan.answer.gaps.has(c.key)) ? (
        <Margins
          classic={classic}
          answer={plan.answer}
          measures={stats}
          names={primary.map((s) => s.label)}
        />
      ) : (
        !one &&
        !plan.missing &&
        (!plan.unlisted || delta) &&
        (classic || (purpose === "compare" && !minimal && !!plan.gap)) && (
          <Explanation plan={plan} column={columns[0]} />
        )
      )}
      {plan.sampleCaution && (
        <p className="note">{cardText(plan.sampleCaution)}</p>
      )}
      {!one && plan.gap?.rounding && (delta || !minimal) && (
        <Rounding gaps={[plan.gap]} directed={delta} />
      )}
    </>
  );
}

// Venue, role and outcome are properties of the requested sample.
// All three entry points use the same values, basis and verified gaps.
export function DimensionHeadline({
  answer: a,
  card,
  inline,
}: {
  answer: Answer;
  card: string;
  inline?: boolean;
}) {
  const { subject, neutral, provisional } = a;
  const rows = a.operands;
  const [first] = rows;
  const names = rows.map((row) => splitLabel(a, row));
  const columns = featured(a.measures, true, card === "Minimal");
  const [c] = columns;
  const art = sharedArt(rows);
  const bars =
    !provisional &&
    !a.limited &&
    !a.records &&
    card === "Comparison" &&
    rows.length > 1;
  const gap = a.gaps.get(c.key);
  const sentence =
    gap && columns.length === 1 ? splitSentence(a, c, gap) : undefined;
  const basis = (x: typeof first, fields = columns) =>
    provisional ? provisional.basis(x, fields) : sampleBasis(x, fields);

  const gameCount =
    c.metric === "games" && c.basis === "count" && columns.length === 1;
  const sampleNoun =
    a.dimension === "venue" && !a.period ? countedSample(a)?.noun : undefined;
  const count = (x: (typeof rows)[number]) =>
    provisional?.get(x)?.count ??
    (a.period && a.dimension === "outcome"
      ? x.games + " GP"
      : x.games === 1 && (sampleNoun === "wins" || sampleNoun === "losses")
        ? "1 game (" + sampleUnit(1, sampleNoun) + ")"
        : sampleCount(x.games!, sampleNoun ?? "games"));
  const notes = inline || provisional ? [] : a.notices;
  const missing = rows.length === 1 && !a.limited ? missingSide(a) : undefined;
  const earlyScope = qualifyFirst(a, columns.length);
  const scope = (!provisional || inline) && (
    <p className="note matchScope">{cardText(scopeParts(a).join(" · "))}</p>
  );
  return (
    <>
      {earlyScope && scope}
      <div className="hero" data-side="compare">
        {subject === "team" && art.team && (
          <div className="matchArt singleClub" aria-hidden="true">
            <Art {...art} large />
          </div>
        )}
        <HeroArt {...art} name={first.name} />
        {provisional && <h4>{provisional.tag}</h4>}
        <h2>
          {art.team && <Art {...art} label={art.team} />} {first.name}
        </h2>
        {bars ? (
          <div className="compareMetricName">
            {columns.length === 1 ? c.label : "By " + a.dimension}
          </div>
        ) : (
          rows.map((x, i) => {
            const shots = !provisional ? shotLine(x, columns) : undefined;
            const support = !shots && basis(x);
            return (
              <div
                key={names[i]}
                className={
                  card === "Minimal" ? "minimalSample" : "headlineSample"
                }
              >
                <div className="contextCondition">
                  {names[i]}
                  {!gameCount && (
                    <>
                      {" "}
                      · <span className="sampleSize">{count(x)}</span>
                    </>
                  )}
                </div>
                <Figures
                  columns={
                    a.records
                      ? [
                          {
                            key: "record",
                            value: a.records.get(x.drill)!.value,
                            title: a.records.get(x.drill)!.unit,
                            record: true,
                          },
                        ]
                      : columns.map((m) => ({
                          key: m.key,
                          value:
                            provisional?.get(x)?.readings[m.key].value ??
                            x.values[m.key].text,
                          title:
                            gameCount && x.games === 1
                              ? "Game"
                              : creditLabel(m, x.values[m.key]),
                          record: m.basis === "record",
                          inputs: shots?.get(m.key),
                        }))
                  }
                />
                {support && (
                  <div className="contextCount">{cardText(support)}</div>
                )}
                {card === "Context" && !provisional && x.dates && (
                  <div className="contextCount">
                    {cardText(dateSpan(...x.dates))}
                  </div>
                )}
              </div>
            );
          })
        )}
        {missing && <div className="contextCondition">{cardText(missing)}</div>}
      </div>
      {bars && (
        <div className="comparisonBars" data-card-content="">
          {columns.map((m) => (
            <SampleBars
              key={m.key}
              title={m.label}
              basis={m.basis}
              showTitle={columns.length > 1}
              rows={rows.map((x, i) => {
                const v = x.values[m.key],
                  record = m.basis === "record";
                return {
                  label: names[i],
                  count: [!gameCount && count(x), record && v.text]
                    .filter(Boolean)
                    .join(" · "),
                  support: record ? undefined : basis(x, [m]),
                  value: v.raw,
                  text: record && x.record ? x.record.percent : v.text,
                };
              })}
            />
          ))}
        </div>
      )}
      {provisional || a.records ? null : columns.length > 1 ? (
        <Margins
          classic={card === "Classic"}
          answer={a}
          measures={columns}
          names={names}
        />
      ) : (
        gap &&
        sentence && (
          <>
            <p className="compareExplanation">
              {sentence.start} <b>{sentence.emphasis}</b> {sentence.end}.
            </p>
            {gap.rounding && <Rounding gaps={[gap]} />}
          </>
        )
      )}
      {neutral && (
        <p className="note separateVenue" data-card-content="">
          {cardText(
            [
              "Neutral",
              !gameCount && count(neutral),
              ...columns.map((m) => neutral.values[m.key].text + " " + m.label),
              basis(neutral),
            ]
              .filter(Boolean)
              .join(" · "),
          )}
        </p>
      )}
      {!a.records && (
        <FeaturedCount shown={columns.length} total={a.measures.length} />
      )}
      {!earlyScope && scope}
      <CardNotes source={a.source} notes={notes} />
    </>
  );
}
