import { roundingExample, type DisplayGap } from "../../lib/quantities";
import { sampleUnit } from "./split";
import { ratioPhrase } from "../../lib/creditRatio";
import { clubName, countedSample } from "./gameScope";
import { plural, doubleName } from "../../lib/resultDisplay";
import { dateCredit, dateDifference } from "../../lib/studyGameField";
import { contextPhrase } from "../../lib/gameContext";
import { teamFieldLine, teamOwner } from "./teamField";
import { teamField } from "../../lib/scoreField";
import { cardText } from "./cardText";
import { highSummary, shortNames } from "./answerComparison";
import {
  countedEvent,
  signedTerm,
  nouns,
  spokenCredit,
  differenceWords,
  distributionName,
  rateNames,
} from "./linePhrase";
import type { Answer } from "./answer";
import type { Measure } from "./answerMeasures";
// The reason stays next to the difference. Extra decimal places are
// calculation detail on screen and travel with the standalone graphic.
export function Rounding({
  gaps,
  directed,
}: {
  gaps: (DisplayGap | undefined)[];
  directed?: boolean;
}) {
  const affected = gaps.filter((g): g is DisplayGap => !!g?.rounding);
  if (!affected.length) return null;
  const examples = affected.flatMap((g) => roundingExample(g, directed) ?? []);
  const kind = affected.every((g) => g.rate)
    ? "percentages"
    : affected.every((g) => g.basis === "average")
      ? "averages"
      : "values";
  const metric =
    gaps.length > 1 && affected.length === 1 && affected[0].math?.label;
  const note =
    (metric
      ? "The " + metric + " gap uses"
      : affected.length === 1
        ? "The difference uses"
        : "Differences use") +
    " unrounded " +
    kind +
    ".";
  if (!examples.length)
    return (
      <p className="note rounding" data-card-content="">
        {note}
      </p>
    );
  return <RoundingDetail note={note} lines={examples} />;
}
export function RoundingDetail({
  note,
  lines,
}: {
  note: string;
  lines: string[];
}) {
  return (
    <details
      className="note rounding"
      data-card-content=""
      key={lines.join("|")}
    >
      <summary>{note}</summary>
      {lines.map((example, i) => (
        <span key={i}>{example}</span>
      ))}
    </details>
  );
}
export function Margins({
  answer: a,
  measures,
  names,
  classic,
}: {
  answer: Answer;
  measures: Measure[];
  names: string[];
  classic?: boolean;
}) {
  const shown = measures.filter((c) => a.gaps.has(c.key));
  if (!shown.length) return null;
  const words =
    classic &&
    a.contrast &&
    a.contrast.fields.length === measures.length &&
    a.contrast.fields.every((c, i) => c === measures[i])
      ? a.contrast.text
      : undefined;
  return (
    <>
      {words ? (
        <p className="compareExplanation">{cardText(words)}</p>
      ) : (
        <div className="differences byStat">
          {measures.map((c) => {
            const gap = a.gaps.get(c.key);
            return (
              <div key={c.key}>
                <span>{c.basis === "record" ? "Win %" : c.label}</span>
                <b>
                  {!gap
                    ? "Unavailable"
                    : !gap.delta
                      ? "Tie"
                      : names[gap.delta < 0 ? 1 : 0] +
                        " by " +
                        gap.magnitude +
                        (gap.rate ? " percentage points" : "")}
                </b>
              </div>
            );
          })}
        </div>
      )}
      {shown.some((c) => a.gaps.get(c.key)?.rounding) && (
        <Rounding gaps={shown.map((c) => a.gaps.get(c.key))} />
      )}
    </>
  );
}

export function BoardDifference({
  answer: a,
  shown,
  measures,
}: {
  answer: Answer;
  measures: Measure[];
  shown?: number;
}) {
  if (!a.comparable) return null;
  const { ordered: rows } = a;
  const [col] = measures;
  const counted = col.metric === "games" ? countedSample(a) : undefined;
  // The winner may be outside a compact preview. Name the entire
  // comparison and don't leave the reader to identify a hidden surname.
  const compact = shown != null && shown < rows.length;
  const names = compact ? rows.map((x) => x.name) : shortNames(rows);
  const among = compact
    ? "Among all " + plural(rows.length, a.subject) + ", "
    : "";
  if (measures.length > 1) {
    if (rows.length === 2)
      return <Margins answer={a} measures={measures} names={names} />;
    const summary = a.highs && highSummary(a, a.highs, measures, names, among);
    return summary ? <p className="matchSummary">{cardText(summary)}</p> : null;
  }
  const event = countedEvent(col);
  const margin = signedTerm(col);
  const label =
    a.period && (col.basis === "record" || col.outcome === "win_pct")
      ? "final win rate"
      : col.basis === "record"
        ? "win percentage"
        : col.basis === "fraction" && doubleName(col.metric)
          ? doubleName(col.metric) + " rate"
          : col.metric === "win_pct"
            ? "win percentage"
            : (rateNames[col.metric] ?? col.label);
  if (rows.length > 2) {
    const lead = a.highs?.get(col.key);
    if (!lead) return null;
    const leaders = lead.leaders.map((i) =>
      compact && a.subject === "team" ? clubName(names[i]) : names[i],
    );
    const winners = new Intl.ListFormat("en").format(leaders);
    if (col.extreme)
      return (
        <p className="matchSummary">
          {cardText(
            lead.tied
              ? "All " +
                  rows.length +
                  " had the same single-game " +
                  col.extreme +
                  "."
              : among +
                  winners +
                  (leaders.length === 1 ? " had " : " shared ") +
                  "the " +
                  (nouns[col.metric]
                    ? (col.extreme === "low" ? "fewest " : "most ") +
                      nouns[col.metric] +
                      " in a game"
                    : (col.extreme === "low" ? "lowest" : "highest") +
                      " single-game " +
                      label) +
                  " (" +
                  lead.text +
                  ").",
          )}
        </p>
      );
    if (col.metric === "games" || event) {
      const line = event
        ? event + "s"
        : (counted?.phrase ?? "qualifying games");
      const group = lead.tied ? "All " + rows.length : among + winners;
      return (
        <p className="matchSummary">
          {group}{" "}
          {lead.tied
            ? "had the same number of"
            : leaders.length === 1
              ? event
                ? "recorded the most"
                : "had the most"
              : "tied for the most"}{" "}
          {cardText(line)}{" "}
          <b>
            ({lead.text}
            {leaders.length > 1 ? " each" : ""})
          </b>
          .
        </p>
      );
    }
    if (lead.tied)
      return (
        <p className="matchSummary">
          All {rows.length} tied in {margin ?? label}.
        </p>
      );
    const note = lead.rounding ? ", based on unrounded values" : "";
    if (!margin && col.basis === "average" && !teamField(col.metric))
      return (
        <p className="matchSummary">
          {among}
          {winners} {leaders.length === 1 ? "led" : "tied for the lead"}
          {compact
            ? ""
            : leaders.length === 1
              ? " this group"
              : " in this group"}{" "}
          with{" "}
          <b>
            {lead.text} {label}
          </b>
          {note}.
        </p>
      );
    return (
      <p className="matchSummary">
        {among}
        {winners} {leaders.length === 1 ? "had" : "shared"} the highest{" "}
        {margin ?? label}
        {col.basis !== "record" && (
          <>
            {" "}
            at <b>{lead.text}</b>
          </>
        )}
        {note}.
      </p>
    );
  }
  const gap = a.gaps.get(col.key);
  if (!gap && col.extreme) return null;
  if (!gap && rows.some((x) => x.values[col.key]?.noAttempts)) return null;
  if (!gap) {
    const missing = rows.filter((x) => x.values[col.key]?.raw == null);
    const issue = missing.length
      ? col.rating
        ? "Verified possession data is missing for "
        : "The requested value is unavailable for "
      : "The difference could not be verified for ";
    return (
      <p className="matchSummary">
        {issue}
        {(missing.length ? missing.map((x) => x.name) : names).join(" and ")}.
      </p>
    );
  }
  const { delta, magnitude, rounding } = gap;
  const [higher, lower] = delta >= 0 ? names : names.slice().reverse();
  const team = a.subject === "team";
  const first = (team ? "The " : "") + higher,
    second = (team ? "the " : "") + lower;
  if (
    !delta &&
    (event ||
      (col.basis === "count" && (col.metric === "games" || col.outcome)))
  ) {
    const value = rows[0].values[col.key].text;
    return (
      <p className="matchSummary">
        {first} and {second} tied with{" "}
        <b>
          {value}{" "}
          {counted
            ? sampleUnit(Number(value), counted.noun) + " " + counted.suffix
            : differenceWords(col, value, a.period).noun}
        </b>{" "}
        each.
      </p>
    );
  }
  if (col.quotient && delta) {
    const amount = col.quotient.share
      ? magnitude +
        " percentage " +
        (Number(magnitude) === 1 ? "point" : "points")
      : magnitude + " more " + ratioPhrase(col.quotient, magnitude);
    return (
      <>
        <p className="matchSummary">
          {first}
          {col.quotient.share ? "’s share of team points was " : " had "}
          <b>{cardText(amount)}</b>
          {col.quotient.share ? " higher than " : " than "}
          {second}
          {col.quotient.share ? "’s." : "."}
        </p>
        {rounding && <Rounding gaps={[gap]} />}
      </>
    );
  }
  const series = distributionName(col, a.period);
  const context =
    margin ||
    (series && "the " + series.phrase) ||
    dateCredit(col.metric)?.phrase ||
    (!a.period && contextPhrase(col.metric, col.basis, team));
  if (context)
    return (
      <>
        <p className="matchSummary">
          {context[0].toUpperCase() + context.slice(1)} was{" "}
          {delta ? (
            <>
              <b>
                {dateDifference(col.metric, magnitude) ??
                  magnitude +
                    (gap.rate
                      ? Number(magnitude) === 1
                        ? " percentage point"
                        : " percentage points"
                      : "") +
                    " higher"}
              </b>{" "}
              for {team ? "the " : ""}
              {higher} than for {second}.
            </>
          ) : (
            <>
              the same for {team ? "the " : ""}
              {higher} and {second}.
            </>
          )}
        </p>
        {rounding && <Rounding gaps={[gap]} />}
      </>
    );
  if (!delta)
    return (
      <p className="matchSummary">
        {first} and {second} tied in <b>{label}</b>.
      </p>
    );
  if (a.winsApart)
    return (
      <p className="matchSummary">
        {first} won{" "}
        <b>
          {a.winsApart} more {a.winsApart === 1 ? "game" : "games"}
        </b>{" "}
        than {second}.
      </p>
    );
  const score = teamFieldLine(col, first, team, gap, a.period);
  if (score)
    return (
      <>
        <p className="matchSummary">
          {score.start} <b>{score.emphasis}</b> than{" "}
          {teamOwner(second, team || col.metric === "game_pts")}.
        </p>
        {rounding && <Rounding gaps={[gap]} />}
      </>
    );
  const { ordinary, average, basis, noun } = differenceWords(
    col,
    magnitude,
    a.period,
  );
  return (
    <>
      <p className="matchSummary">
        {gap.rate ? (
          <>
            {first} led {second} in {label} by{" "}
            <b>
              {magnitude} percentage
              {Number(magnitude) === 1 ? " point" : " points"}
            </b>
            .
          </>
        ) : ordinary ? (
          <>
            {first}{" "}
            {average ? "averaged" : col.basis === "count" ? "had" : "recorded"}{" "}
            <b>
              {spokenCredit(magnitude)} more{" "}
              {counted
                ? [sampleUnit(Number(magnitude), counted.noun), counted.suffix]
                    .filter(Boolean)
                    .join(" ")
                : noun}
              {basis}
            </b>{" "}
            than {second}.
          </>
        ) : (
          <>
            {label} was <b>{magnitude} higher</b> for {team ? "the " : ""}
            {higher} than for {second}.
          </>
        )}
      </p>
      {rounding && <Rounding gaps={[gap]} />}
    </>
  );
}
