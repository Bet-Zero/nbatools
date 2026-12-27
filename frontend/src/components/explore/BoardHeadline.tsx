import SingleHero from "./SingleHero";
import { featured, planBoard } from "./presentation";
import { shootingRank } from "../../lib/shooting";
import { rowArt } from "./artwork";
import { useContext, type CSSProperties } from "react";
import type { GameResult, ResultRow } from "../../api/search";
import {
  canSetAttempts,
  describeScope,
  matchupStat,
  opposingPair,
} from "../../lib/search";
import { amount, plural } from "../../lib/resultDisplay";
import { Settings } from "../../hooks/preferences";
import { name, cardValue, type Column } from "./boardColumns";
import { BoardDifference } from "./BoardDifference";
import { lineStory, routineNote } from "./lineStory";
import { rankAnswer, rankedSample } from "./rankAnswer";
import Art, { HeroArt } from "./Art";
import "./boardHeadline.css";

export function BoardHeadline({
  result: data,
  columns: requested,
  style,
  heading,
  total,
}: {
  result: GameResult;
  columns: Column[];
  style: string;
  heading: string;
  total: number;
}) {
  const { accent } = useContext(Settings);
  const q = data.request;
  const ranked = !!q.rank;
  const shooting = shootingRank(data);
  const lead = data.rows[0];
  const primary = requested[0];
  const {
    id,
    opponent,
    teammate,
    listed,
    missing,
    pair,
    stacked,
    shown,
    duel,
    multiple,
    canCompare,
    verified,
  } = planBoard(data, total);
  const sample = verified ? rankedSample(data) : undefined;
  const columns = featured(
    requested.filter((c) => c === primary || !sample?.support.has(c.key)),
    multiple,
    style === "Minimal",
  );
  const ranking = ranked && !multiple && rankAnswer(data, primary.title);
  const solo = lineStory(data, requested);
  const tell = style === "Classic" && solo;
  const line = !!q.analysis || q.calculation === "games";
  const sampleNote =
    "Separate player appearances. Add head to head for opposing games.";
  const separate =
    data.notes.includes(sampleNote) ||
    (multiple &&
      !ranked &&
      q.subject !== "team" &&
      !q.steps.some((s) => opposingPair(q, s)));
  const support = describeScope(
    q,
    data.identities,
    !ranked && !!listed && total === listed.length && total <= 6,
    undefined,
    opponent ? "opponent" : undefined,
  );
  const values = shown
    .map((r) => primary.get(r))
    .filter((x): x is number => x != null);
  const low = Math.min(0, ...values),
    high = Math.max(0, ...values);
  const scaled =
    style === "Comparison" &&
    verified &&
    !ranked &&
    multiple &&
    !data.has_more &&
    shown.length === total &&
    high > low &&
    values.length === shown.length;
  const scaleLabel = (x: number) =>
    primary.fraction ? (100 * x).toFixed(1) + "%" : x.toFixed(1);
  const title = ranked
    ? heading +
      " · " +
      plural(
        data.qualified_group_count ?? data.group_count,
        q.subject === "team" ? "team" : "player",
      )
    : missing?.length
      ? "Partial comparison"
      : heading;
  function bases(r: ResultRow) {
    if (shooting && !q.analysis) return shooting.inputs(r).basis;
    const formatBasis = (num?: number | null, den?: number | null) =>
      amount(num) + "/" + amount(den);
    const basis = q.analysis
      ? columns.flatMap((c) => {
          if (shooting && shooting.key === c.key) {
            const label = columns.length === 1 ? "" : c.title + " ";
            return [label + shooting.inputs(r).basis];
          }
          const parts = r.rate_inputs?.[c.key as keyof typeof r.rate_inputs];
          return parts ? [c.title + " " + formatBasis(...parts)] : [];
        })
      : r.sample.numerator != null && r.sample.denominator != null
        ? [formatBasis(r.sample.numerator, r.sample.denominator)]
        : [];
    const empty =
      q.calculation === "rate" &&
      !q.analysis &&
      r.sample.denominator === 0 &&
      (canSetAttempts.has(q.metric) || q.metric === "ts_pct");
    if (empty)
      basis.push(
        q.metric === "fta_rate" ? "No field goal attempts" : "No attempts",
      );
    return basis.join(" · ");
  }
  return (
    <>
      {solo ? (
        <SingleHero
          who={name(lead)}
          art={rowArt(lead, q)}
          tag={solo.condition}
          readings={columns.map((c) => ({
            unit:
              ["games", "count"].includes(q.calculation) &&
              lead.sample.performances === 1 &&
              c.title === "games"
                ? "game"
                : c.title,
            value: cardValue(lead, c),
            missing: c.get(lead) == null,
          }))}
          basis={(columns.length === 1 && solo.shots) || bases(lead)}
        />
      ) : (
        <div
          className={
            "hero boardHero" +
            (duel ? " paired" : "") +
            (stacked || (ranked && shown.length > 1) ? " stacked" : "")
          }
        >
          {shown.length === 1 &&
            q.subject === "team" &&
            lead.team_abbrs?.length === 1 && (
              <div className="matchArt singleClub" aria-hidden="true">
                <Art {...rowArt(lead, q)} />
              </div>
            )}
          {shown.length === 1 && (
            <HeroArt {...rowArt(lead, q)} name={name(lead)} />
          )}
          {(ranked || !!missing?.length) && <h4>{title}</h4>}
          {duel && (
            <span className="versus" aria-hidden="true">
              VS
            </span>
          )}
          {shown.map((r, i) => {
            const club =
              r.team_abbrs?.length === 1 ? r.team_abbrs[0] : undefined;
            const v = primary.get(r);
            const basis = bases(r);
            const showMeasure = !line || ranked || columns.length === 1;
            const codes = r.team_abbrs?.join("/");
            return (
              <div
                className="cardSubject"
                key={id(r)}
                style={
                  {
                    "--person": accent(club, i === 1 && !!teammate),
                  } as CSSProperties
                }
              >
                {multiple && (
                  <div className="matchArt" aria-hidden="true">
                    {q.subject === "team" ? (
                      <Art {...rowArt(r, q)} />
                    ) : (
                      <HeroArt
                        {...rowArt(r, q)}
                        name={name(r)}
                        alternate={teammate && i === 1}
                      />
                    )}
                  </div>
                )}
                <div className="matchIdentity">
                  <h2>
                    {!multiple && q.subject !== "team" && (
                      <Art {...rowArt(r, q)} label={codes} />
                    )}
                    {name(r)}
                  </h2>
                  {multiple && (
                    <small>
                      {codes && q.subject !== "team" && codes + " · "}
                      <span>
                        {q.analysis
                          ? plural(r.sample.performances, "game")
                          : amount(r.sample.performances) + " GP"}
                      </span>
                    </small>
                  )}
                </div>
                {opponent && <h4>Against {opponent}</h4>}
                {showMeasure && (
                  <div className="heroValue">
                    <strong className={v == null ? "wordValue" : undefined}>
                      {cardValue(r, primary)}
                    </strong>{" "}
                    <span>{primary.title}</span>
                  </div>
                )}
                {(!multiple ||
                  q.calculation === "record" ||
                  style === "Context") && (
                  <small className="sampleBasis">
                    {!multiple &&
                      plural(r.sample.performances, sample?.noun ?? "game")}
                    {q.calculation === "record" && typeof r.value === "number"
                      ? (multiple ? "" : " · ") +
                        (100 * r.value).toFixed(1) +
                        "% wins"
                      : style === "Context" &&
                          q.calculation === "average" &&
                          !q.analysis &&
                          r.sample.total != null
                        ? (multiple ? "" : " · ") +
                          amount(Number(r.sample.total.toFixed(2))) +
                          " " +
                          matchupStat(q.metric) +
                          " total"
                        : ""}
                  </small>
                )}
                {r.evidence?.eligibility_complete &&
                  r.missing?.some(
                    (k) =>
                      (k === "total_minutes" || k === "avg_minutes") &&
                      sample?.support.has(k),
                  ) && (
                    <small>Minutes cutoff met · Exact time unavailable</small>
                  )}
                {line && columns.length > 1 && (
                  <div className="multi singleStats" data-size={columns.length}>
                    {columns.slice(ranked ? 1 : 0).map((c) => (
                      <b key={c.key}>
                        <span>{cardValue(r, c)}</span> {c.title}
                      </b>
                    ))}
                  </div>
                )}
                {scaled && v != null && (
                  <span className="barTrack">
                    <span
                      style={{
                        marginLeft:
                          (100 * (Math.min(0, v) - low)) / (high - low) + "%",
                        width: (100 * Math.abs(v)) / (high - low) + "%",
                      }}
                    />
                    {low < 0 && high > 0 && (
                      <i style={{ left: (-100 * low) / (high - low) + "%" }} />
                    )}
                  </span>
                )}
                {basis && <small className="shotBasis">{basis}</small>}
                {style === "Context" &&
                  r.sample.start_date &&
                  r.sample.end_date && (
                    <small>
                      {r.sample.start_date} – {r.sample.end_date}
                    </small>
                  )}
              </div>
            );
          })}
          {scaled && (
            <small className="scale">
              {primary.title === "W–L" ? "Win %" : primary.title} · Common scale{" "}
              {scaleLabel(low)} to {scaleLabel(high)}
            </small>
          )}
          {ranked && (lead.tied ?? 0) > 1 && (
            <small className="scale">
              {lead.tied} tied for first
              {lead.tied! > shown.length
                ? " · See table for all displayed leaders"
                : ""}
            </small>
          )}
          {!ranked && shown.length < total && (
            <small>
              First {shown.length} of {total} · See the full comparison below.
            </small>
          )}
        </div>
      )}
      {missing?.length ? (
        <p>
          No qualifying sample for {missing.join(", ")}.{" "}
          {pair || total === 1 ? "No difference calculated." : ""}
        </p>
      ) : null}
      {canCompare && style !== "Minimal" && (
        <BoardDifference result={data} rows={shown} columns={columns} />
      )}
      {ranking && <p className="matchSummary">{ranking.summary}</p>}
      {solo ? (
        <>
          {tell && (
            <p className="matchSummary">
              {tell.lead}
              <b>{tell.value}</b>
              {tell.end}
            </p>
          )}
          {!tell && solo.context && (
            <p className="matchScope">
              {solo.context.split(" · ").map((part, i) => (
                <span className="scopePart" key={i}>
                  {i ? " · " : ""}
                  {part}
                </span>
              ))}
            </p>
          )}
          {(solo.extra || solo.fallback) && (
            <p className="note">{solo.fallback || solo.extra}</p>
          )}
          {style === "Context" && (
            <p className="note sampleDetail">
              {[
                q.calculation === "average" &&
                  !q.analysis &&
                  lead.sample.total != null &&
                  amount(lead.sample.total) +
                    " " +
                    matchupStat(q.metric) +
                    " total",
                q.calculation !== "games" &&
                  solo.record &&
                  !q.steps.some((s) => "wl" in s) &&
                  q.calculation !== "record" &&
                  solo.record + " W–L",
                solo.years,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          )}
        </>
      ) : (
        <p
          className={
            ranking || multiple || style === "Minimal" ? "note matchScope" : ""
          }
        >
          {ranking ? ranking.scope : (sample?.scope ?? support)}
          {sample?.noMinimum && " · No minimum games set"}
          {shooting?.absence && " · " + shooting.absence}
          {separate && " · Separate appearances"}
        </p>
      )}
      {(q.analysis || (ranked && q.calculation === "average")) &&
        shown.some((r) => r.sample.performances < 5) && (
          <p className="note">
            Small sample · Fewer than five games for{" "}
            {shown
              .filter((r) => r.sample.performances < 5)
              .map(name)
              .join(" and ")}
            .
          </p>
        )}
      {q.analysis?.top != null &&
        ((!ranking && !sample?.scope) || !!data.extra_ties) && (
          <p className="note">
            Top {q.analysis.top} ranks including ties
            {data.extra_ties
              ? " · " + plural(data.extra_ties, "extra row")
              : ""}
          </p>
        )}
      {(sample?.notes ?? data.notes)
        .filter(
          (n) =>
            (!routineNote(n) ||
              (n.startsWith("NBA TeamGameLogs") &&
                (requested.some((c) => c.metric === "tov") ||
                  q.steps.some((s) => "stat" in s && s.stat === "tov")))) &&
            n !== sampleNote &&
            !(
              sample &&
              shooting?.absence &&
              n ===
                "No attempt minimum was requested. Small samples can lead the ranking."
            ) &&
            (!n.startsWith("Team minutes use") ||
              requested.some((c) => c.metric === "minutes")),
        )
        .map((n) => (
          <p className="note" key={n}>
            {solo?.career && n.startsWith("Career and all-time coverage begins")
              ? "Database coverage starts in " +
                q.season.replace("-", "–") +
                "."
              : n}
          </p>
        ))}
    </>
  );
}
