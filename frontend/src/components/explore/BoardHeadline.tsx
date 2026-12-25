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
import { lineStory } from "./lineStory";
import { rankAnswer } from "./rankAnswer";
import Art, { HeroArt } from "./Art";
import "./boardHeadline.css";

export function BoardHeadline({
  result: data,
  columns,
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
  const primary = columns[0];
  const teammate =
    lead.team_abbrs?.length === 1 &&
    data.rows.every(
      (r) =>
        r.team_abbrs?.length === 1 && r.team_abbrs[0] === lead.team_abbrs?.[0],
    );
  const listed = q.subject === "team" ? q.team_ids : q.player_ids;
  const identities =
    q.subject === "team" ? data.identities?.teams : data.identities?.players;
  const id = (r: ResultRow) => (q.subject === "team" ? r.team_id : r.player_id);
  const absent =
    !data.has_more && !q.limit && !ranked
      ? listed?.filter((x) => !data.rows.some((r) => id(r) === x))
      : [];
  const missing = absent?.map(
    (x) => identities?.find((v) => v.id === x)?.name || "#" + x,
  );
  const pair = !ranked && total === 2;
  const stacked = !ranked && total > 2;
  // Sorting the evidence or reversing a displayed page never reverses
  // the server's signed comparison. Use the operands' identities.
  const pairRows =
    pair && data.comparison
      ? [data.comparison.first, data.comparison.second].flatMap((key) =>
          data.rows.filter((r) => id(r) === key),
        )
      : undefined;
  const rows = (
    ranked ? data.rows.filter((r) => r.rank === 1) : (pairRows ?? data.rows)
  ).slice(0, stacked ? 6 : 5);
  const shown = rows.length ? rows : [lead];
  const duel = pair && shown.length === 2;
  const multiple = shown.length > 1;
  const ranking = ranked && !multiple && rankAnswer(data, primary.title);
  const solo = !ranked && !multiple && lineStory(data, columns);
  const tell = style === "Classic" && solo;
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
  );
  const values = shown
    .map((r) => primary.get(r))
    .filter((x): x is number => x != null);
  const low = Math.min(0, ...values),
    high = Math.max(0, ...values);
  const scaled =
    style === "Comparison" && high > low && values.length === shown.length;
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
        {(!multiple || ranked || !!missing?.length) && !solo && (
          <h4>{title}</h4>
        )}
        {duel && (
          <span className="versus" aria-hidden="true">
            VS
          </span>
        )}
        {shown.map((r, i) => {
          const club = r.team_abbrs?.length === 1 ? r.team_abbrs[0] : undefined;
          const v = primary.get(r);
          const basis = bases(r);
          const showMeasure = !q.analysis || ranked || columns.length === 1;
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
              {solo && solo.condition && <h4>{solo.condition}</h4>}
              {showMeasure && (
                <div className="heroValue">
                  <strong className={v == null ? "wordValue" : undefined}>
                    {cardValue(r, primary)}
                  </strong>{" "}
                  {primary.title}
                </div>
              )}
              {!tell &&
                (!multiple ||
                  q.calculation === "record" ||
                  style === "Context") && (
                  <small className="sampleBasis">
                    {!multiple && plural(r.sample.performances, "game")}
                    {q.calculation === "record" && typeof r.value === "number"
                      ? (multiple ? "" : " · ") +
                        (100 * r.value).toFixed(1) +
                        "% wins"
                      : q.calculation === "average" &&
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
              {q.analysis && columns.length > 1 && (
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
              {basis && <small>{basis}</small>}
              {style === "Context" && (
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
      {missing?.length ? (
        <p>
          No qualifying sample for {missing.join(", ")}.{" "}
          {pair || total === 1 ? "No difference calculated." : ""}
        </p>
      ) : null}
      {!missing?.length &&
        (pairRows?.length === 2 || (stacked && shown.length === total)) && (
          <BoardDifference result={data} rows={shown} columns={columns} />
        )}
      {ranking && <p className="matchSummary">{ranking.summary}</p>}
      {tell ? (
        <p className="matchSummary">
          {tell.lead}
          <b>{tell.value}</b>
          {tell.end}
        </p>
      ) : (
        <p
          className={
            ranking || multiple || style === "Minimal" ? "note matchScope" : ""
          }
        >
          {ranking ? ranking.scope : support}
          {shooting?.absence && " · " + shooting.absence}
          {separate && " · Separate appearances"}
        </p>
      )}
      {q.analysis && shown.some((r) => r.sample.performances < 5) && (
        <p className="note">
          Small sample · Fewer than five games for{" "}
          {shown
            .filter((r) => r.sample.performances < 5)
            .map(name)
            .join(" and ")}
          .
        </p>
      )}
      {q.analysis?.top != null && (!ranking || !!data.extra_ties) && (
        <p className="note">
          Top {q.analysis.top} ranks including ties
          {data.extra_ties ? " · " + plural(data.extra_ties, "extra row") : ""}
        </p>
      )}
      {data.notes
        .filter(
          (n) =>
            n !== "Regular season by default." &&
            n !== sampleNote &&
            (!n.startsWith("Team minutes use") ||
              columns.some((c) => c.metric === "minutes")),
        )
        .map((n) => (
          <p className="note" key={n}>
            {n}
          </p>
        ))}
    </>
  );
}
