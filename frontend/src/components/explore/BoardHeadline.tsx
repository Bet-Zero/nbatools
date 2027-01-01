import CardNotes from "./CardNotes";
import { sampleClubs } from "../../lib/artworkEras";
import { seasonDashes } from "../../lib/displayDates";
import { tagged, notice } from "../../api/notes";
import { scopeParts } from "./answerScope";
import { tiedCutoff } from "../../lib/statLines";
import { ComparisonScale } from "./ComparisonScale";
import { barDomain } from "../../lib/quantities";
import AnswerHeadline from "./AnswerHeadline";
import { answerFor, type Answer } from "./answer";

import { featured, planBoard } from "./presentation";
import { efficiency, shootingInputs } from "../../lib/shooting";
import { rowArt } from "./artwork";
import { useContext, type CSSProperties } from "react";
import type { GameResult, ResultRow } from "../../api/search";
import { canSetAttempts, describeScope, matchupStat } from "../../lib/search";
import {
  shotCounts,
  amount,
  plural,
  basketballNumber,
} from "../../lib/resultDisplay";
import { Settings } from "../../hooks/preferences";
import { name, cardValue, type Column } from "./boardColumns";
import { dateSpan } from "./gameScope";
import { cardText } from "./cardText";
import { routineNote, turnoverDefinition } from "./answerNotes";
import { shot, verifiedShots } from "./linePhrase";
import { sampleCount } from "./split";
import { boardLeader, rankAnswer, rankedSample } from "./rankAnswer";
import Art, { HeroArt, MatchArt } from "./Art";
import "./boardHeadline.css";

export function BoardHeadline({
  result: data,
  columns: requested,
  answer = answerFor(data, requested),
  style,
  heading,
  total,
}: {
  result: GameResult;
  answer?: Answer;
  columns: Column[];
  style: string;
  heading: string;
  total: number;
}) {
  const { accent } = useContext(Settings);
  if (answer.layout) return <AnswerHeadline answer={answer} style={style} />;
  const q = data.request;
  const ranked = !!q.rank;
  const shooting = answer.shooting;
  const lead = data.rows[0];
  const primary = requested[0];
  const {
    id,
    opponent,
    teammate,
    listed,
    missing,
    stacked,
    shown,
    duel,
    multiple,
    canCompare,
    verified,
  } = planBoard(data, total, answer);
  const sample = verified ? rankedSample(data) : undefined;
  const columns = featured(
    requested.filter((c) => c === primary || !sample?.support.has(c.key)),
    multiple,
    style === "Minimal",
  );
  const ranking =
    ranked && !multiple ? rankAnswer(data, primary.title) : undefined;
  const leader = ranked && verified && boardLeader(data, primary, sample);
  const classic = style === "Classic";
  const shortRank =
    ranking && (!leader || !ranking.games || (!classic && style !== "Minimal"))
      ? ranking
      : undefined;
  const tieCount =
    ranked && leader && (lead.tied ?? 0) > 1 ? lead.tied : undefined;
  const absence =
    leader && !tieCount && !multiple ? sample?.absence : undefined;
  const teamGames = absence?.teamGames;
  const appearances =
    teamGames &&
    teamGames > 1 &&
    lead.sample.performances === lead.sample.games &&
    lead.sample.games === lead.game_ids?.length &&
    lead.sample.games <= teamGames &&
    new Set(lead.game_ids).size === lead.sample.games
      ? (lead.sample.games === teamGames
          ? "All "
          : lead.sample.games + " of ") + plural(teamGames, "team game")
      : undefined;
  const small = shown.filter((r) => r.sample.performances < 5);
  const few =
    (q.analysis || (ranked && q.calculation === "average")) && small.length > 0;
  const line = !!q.analysis || q.calculation === "games";
  const separate =
    !!notice(data, "separate_samples") ||
    (multiple && !ranked && q.subject !== "team" && !answer.meetings);
  const support =
    !ranked && answer.meetings
      ? scopeParts(answer).join(" · ")
      : describeScope(
          ranked ? { ...q, rank: null } : q,
          data.identities,
          ranked
            ? !q.player_ids?.length && !q.team_ids?.length
            : !!listed && total === listed.length && total <= 6,
          ranked ? false : undefined,
          opponent ? "opponent" : undefined,
        );
  const values = shown
    .map((r) => primary.get(r))
    .filter((x): x is number => x != null);
  const domain = barDomain(values, primary.basis);
  const { low, high } = domain;
  const scaled =
    style === "Comparison" &&
    verified &&
    !ranked &&
    multiple &&
    !data.has_more &&
    shown.length === total &&
    high > low &&
    values.length === shown.length;
  const scaleLabel = (x: number) => basketballNumber(x, primary.fraction);
  const field = plural(
    data.qualified_group_count ?? data.group_count,
    q.subject === "team" ? "team" : "player",
  );
  const title = ranked
    ? heading +
      " · " +
      (tieCount
        ? tieCount +
          " tied for first" +
          (tieCount > shown.length ? " · " + shown.length + " shown" : "")
        : field)
    : missing?.length
      ? "Partial comparison"
      : heading;
  function bases(r: ResultRow) {
    if (shooting && !q.analysis) return shooting.inputs(r).basis;
    // A decimal weighted numerator is not a made basket. Give actual shot
    // volume for efficiency-only lines and keep the math in What counted.
    const explained = verified && canCompare;
    if (explained && columns.every((c) => c.fraction && efficiency(c.metric)))
      return shootingInputs(
        r,
        columns.some((c) => c.metric === "ts_pct") ? "ts_pct" : "efg_pct",
      ).volume;
    const formatBasis = (num?: number | null, den?: number | null) =>
      amount(num) + "/" + amount(den);
    const basis = q.analysis
      ? columns.flatMap((c) => {
          if (explained && c.fraction && efficiency(c.metric)) return [];
          if (shooting && shooting.key === c.key) {
            const label = columns.length === 1 ? "" : c.title + " ";
            return [label + shooting.inputs(r).basis];
          }
          if (
            c.key === "win_pct" &&
            columns.some((x) => x.key === "wins") &&
            columns.some((x) => x.key === "losses")
          )
            return [];
          const parts = r.rate_inputs?.[c.key as keyof typeof r.rate_inputs];
          if (
            explained &&
            c.fraction &&
            shot[c.metric] &&
            c.get(r) != null &&
            !verifiedShots(parts, c.get(r))
          )
            return [];
          if (!parts) return [];
          return [
            shot[c.metric]
              ? shotCounts(c.metric, amount(parts[0]), amount(parts[1]))
              : c.title + " " + formatBasis(...parts),
          ];
        })
      : q.calculation === "rate" &&
          r.sample.numerator != null &&
          r.sample.denominator != null
        ? [
            shot[q.metric]
              ? shotCounts(
                  q.metric,
                  amount(r.sample.numerator),
                  amount(r.sample.denominator),
                )
              : formatBasis(r.sample.numerator, r.sample.denominator),
          ]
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
          (ranked && !multiple ? " rankedHero" : "") +
          (duel ? " paired" : "") +
          (stacked || (ranked && shown.length > 1) ? " stacked" : "")
        }
      >
        {shown.length === 1 &&
          q.subject === "team" &&
          sampleClubs(lead).length === 1 && (
            <div className="matchArt singleClub" aria-hidden="true">
              <Art {...rowArt(lead, q)} large />
            </div>
          )}
        {shown.length === 1 && (
          <HeroArt {...rowArt(lead, q)} name={name(lead)} />
        )}
        {((ranked && multiple) || !!missing?.length) && <h4>{title}</h4>}
        {duel && (
          <span className="versus" aria-hidden="true">
            VS
          </span>
        )}
        {shown.map((r, i) => {
          const clubs = sampleClubs(r);
          const club = clubs.length === 1 ? clubs[0] : undefined;
          const v = primary.get(r);
          const basis = bases(r);
          const showMeasure = !line || ranked || columns.length === 1;
          const codes = clubs.join("/");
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
                <MatchArt
                  art={rowArt(r, q)}
                  name={name(r)}
                  large={!stacked}
                  alternate={teammate && i === 1}
                />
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
              {ranked && !multiple && (
                <h4>
                  {lead.rank === 1 && leader
                    ? tieCount
                      ? tieCount + " tied for first"
                      : "#1 · " + field
                    : heading}
                </h4>
              )}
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
                    (appearances ??
                      (ranking?.games
                        ? sampleCount(r.sample.performances, ranking.games)
                        : plural(
                            r.sample.performances,
                            sample?.noun ?? "game",
                          )))}
                  {q.calculation === "record" && typeof r.value === "number"
                    ? (multiple ? "" : " · ") +
                      basketballNumber(r.value, true) +
                      " wins"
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
                ) && <small>Minutes cutoff met · Exact time unavailable</small>}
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
                <ComparisonScale value={v} domain={domain} />
              )}
              {basis && <small className="shotBasis">{cardText(basis)}</small>}
              {style === "Context" &&
                r.sample.start_date &&
                r.sample.end_date && (
                  <small>
                    {appearances &&
                      r.sample.games !== teamGames &&
                      "Player appearances · "}
                    {cardText(dateSpan(r.sample.start_date, r.sample.end_date))}
                  </small>
                )}
            </div>
          );
        })}
        {scaled && (
          <small className="scale">
            {primary.basis === "record" ? "Win %" : primary.title} · Common
            scale {scaleLabel(low)} to {scaleLabel(high)}
          </small>
        )}
        {!ranked && shown.length < total && (
          <small>
            First {shown.length} of {total} · See the full comparison below.
          </small>
        )}
      </div>
      {missing && <p>{missing}</p>}
      {multiple &&
        !ranked &&
        !missing?.length &&
        classic &&
        (!canCompare ||
          shown.some((r) => !Number.isFinite(primary.get(r)))) && (
          <p className="matchSummary">
            {shown.some((r) => !Number.isFinite(primary.get(r)))
              ? "A verified " +
                primary.title +
                " is unavailable for " +
                shown
                  .filter((r) => !Number.isFinite(primary.get(r)))
                  .map(name)
                  .join(" and ") +
                "."
              : "Each " +
                (q.subject === "team" ? "team’s" : "player’s") +
                " " +
                primary.title +
                " is based on the games shown for them."}
          </p>
        )}
      {leader && classic && !shortRank && (
        <p className="matchSummary">{cardText(leader)}</p>
      )}
      {shortRank && (
        <p className="matchSummary">{cardText(shortRank.summary)}</p>
      )}
      <p
        className={
          ranked || multiple || style === "Minimal" ? "note matchScope" : ""
        }
      >
        {cardText(
          seasonDashes(
            classic && absence
              ? absence.period
              : (ranking?.scope ?? sample?.scope ?? support),
          ),
        )}
        {few && !multiple && " · Small sample"}
        {sample?.noMinimum && (
          <>
            {" "}
            · <span className="scopePart">No minimum games set</span>
          </>
        )}
        {shooting?.absence && " · " + shooting.absence}
        {separate &&
          " · " +
            (!q.period && (!q.basis || q.basis === "game")
              ? "All qualifying games per player"
              : "Each player’s own sample")}
      </p>
      {few && multiple && (
        <p className="note">
          Small sample · Fewer than five games for{" "}
          {small.map(name).join(" and ")}.
        </p>
      )}
      {q.analysis?.top != null &&
        ((!ranking && !sample?.scope) || !!data.extra_ties) && (
          <p className="note">
            {tiedCutoff(q.analysis.top)}
            {data.extra_ties
              ? " · " + plural(data.extra_ties, "extra row")
              : ""}
          </p>
        )}
      <CardNotes
        source={data}
        notes={(sample?.notes ?? data.notes).filter(
          (n) =>
            (turnoverDefinition(data, n)
              ? requested.some((c) => c.metric === "tov") ||
                q.steps.some((s) => "stat" in s && s.stat === "tov")
              : !routineNote(n, data)) &&
            !tagged(data, n, "separate_samples") &&
            !(shooting?.absence && tagged(data, n, "no_attempt_floor")),
        )}
      />
    </>
  );
}
