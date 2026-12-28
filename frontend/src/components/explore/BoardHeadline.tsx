import SingleHero from "./SingleHero";
import { outcomeRange } from "../../lib/studyDisplay";
import { featured, planBoard } from "./presentation";
import { efficiency, shootingInputs, shootingRank } from "../../lib/shooting";
import { rowArt } from "./artwork";
import { useContext, type CSSProperties } from "react";
import type { GameResult, ResultRow } from "../../api/search";
import {
  canSetAttempts,
  describeScope,
  matchupStat,
  opposingPair,
} from "../../lib/search";
import { amount, plural, basketballNumber } from "../../lib/resultDisplay";
import { Settings } from "../../hooks/preferences";
import { name, cardValue, type Column } from "./boardColumns";
import { BoardDifference } from "./BoardDifference";
import { dateSpan } from "./gameScope";
import { cardText } from "./cardText";
import {
  outsideFranchiseEra,
  lineStory,
  displayNote,
  routineNote,
  turnoverDefinition,
} from "./lineStory";
import {
  shootingLine,
  shot,
  supportingStats,
  verifiedShots,
} from "./linePhrase";
import { sampleCount } from "./split";
import { boardLeader, rankAnswer, rankedSample } from "./rankAnswer";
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
    meetings,
  } = planBoard(data, total);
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
  const solo = lineStory(data, featured(requested, false));
  const coverage = solo?.coverage(style === "Context", classic);
  const tell = style === "Classic" && solo;
  const observed = solo?.observed;
  const shotPairs =
    solo && q.analysis && !observed ? shootingLine(lead, columns) : undefined;
  const remaining =
    solo && q.analysis && !observed && style !== "Minimal"
      ? supportingStats(lead, requested.slice(columns.length))
      : undefined;
  const possible =
    observed &&
    columns.flatMap((c) => {
      const e = lead.evidence,
        range = e?.value_ranges[c.key];
      return range && e?.uncertain_measures.includes(c.key)
        ? [c.title + " " + outcomeRange(range, c.key, !!c.fraction)]
        : [];
    });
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
    ranked ? { ...q, rank: null } : meetings ? { ...q, steps: [] } : q,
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
    const explained = verified && !observed && (solo || canCompare);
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
          const label =
            c.metric === "fg3_pct"
              ? "3PM/3PA"
              : c.metric === "fg_pct"
                ? "FGM/FGA"
                : c.metric === "ft_pct"
                  ? "FTM/FTA"
                  : c.title;
          return parts ? [label + " " + formatBasis(...parts)] : [];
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
          tag={(tell && tell.focus) || solo.condition}
          readings={columns.map((c, i) => ({
            makes: shotPairs?.[i],
            frequency: !!solo.frequency,
            unit:
              solo.frequency ??
              solo.countUnit ??
              (["games", "count"].includes(q.calculation) &&
              lead.sample.performances === 1 &&
              c.title === "games"
                ? "game"
                : c.title),
            value: cardValue(lead, c),
            missing: c.get(lead) == null,
          }))}
          basis={
            solo.frequency || shotPairs
              ? undefined
              : (columns.length === 1 && solo.shots) ||
                solo.overall ||
                bases(lead)
          }
        />
      ) : (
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
            lead.team_abbrs?.length === 1 && (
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
                      <Art {...rowArt(r, q)} large={!stacked} />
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
                      {appearances &&
                        r.sample.games !== teamGames &&
                        "Player appearances · "}
                      {cardText(
                        dateSpan(r.sample.start_date, r.sample.end_date),
                      )}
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
      {canCompare && style !== "Minimal" && (
        <BoardDifference
          result={data}
          rows={shown}
          columns={classic ? [primary] : columns}
        />
      )}
      {leader && classic && !shortRank && (
        <p className="matchSummary">{cardText(leader)}</p>
      )}
      {shortRank && (
        <p className="matchSummary">{cardText(shortRank.summary)}</p>
      )}
      {solo ? (
        <>
          {tell && (
            <p className="matchSummary">
              {cardText(tell.lead)}
              <b>{cardText(tell.value)}</b>
              {cardText(tell.end)}
            </p>
          )}
          {!tell && solo.context && (
            <p className="matchScope">
              {solo.context.split(" · ").map((part, i) => (
                <span className="scopePart" key={i}>
                  {i ? <i aria-hidden="true"> · </i> : ""}
                  {cardText(part)}
                </span>
              ))}
            </p>
          )}
          {remaining && (
            <p className="note supportingStats">
              {remaining.map((part, i) => (
                <span key={i}>{cardText(part)}</span>
              ))}
            </p>
          )}
          {observed && (
            <p className="note">
              {cardText(
                "Partial · Excludes " +
                  plural(observed.excluded, "game") +
                  " that may also qualify." +
                  (possible?.length
                    ? " Possible ranges · " + possible.join(" · ")
                    : ""),
              )}
            </p>
          )}
          {coverage && <p className="note">{cardText(coverage)}</p>}
          {(solo.extra || solo.fallback) && (
            <p className="note">{solo.fallback || solo.extra}</p>
          )}
          {style === "Context" && (
            <p className="note sampleDetail">
              {cardText(
                [
                  q.calculation === "average" &&
                    !solo.frequency &&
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
                  .join(" · "),
              )}
            </p>
          )}
        </>
      ) : (
        <p
          className={
            ranked || multiple || style === "Minimal" ? "note matchScope" : ""
          }
        >
          {cardText(
            (classic && absence
              ? absence.period
              : (ranking?.scope ?? sample?.scope ?? support)
            ).replace(/\b(\d{4})-(\d{2})(?!-\d{2})\b/g, "$1–$2"),
          )}
          {meetings && (
            <> · {cardText(plural(meetings, "head-to-head game"))}</>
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
      )}
      {few && multiple && (
        <p className="note">
          Small sample · Fewer than five games for{" "}
          {small.map(name).join(" and ")}.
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
            (turnoverDefinition(n)
              ? requested.some((c) => c.metric === "tov") ||
                q.steps.some((s) => "stat" in s && s.stat === "tov")
              : !routineNote(n)) &&
            n !== sampleNote &&
            !(
              solo &&
              q.steps.some(
                (step) =>
                  "stat" in step && step.min_value != null && !step.strict_min,
              ) &&
              n ===
                "A game threshold without a comparison means at least that much. Say exactly to require equality."
            ) &&
            n !== observed?.note &&
            !(observed && n === "Uncertain values use verified games only.") &&
            !(
              solo?.career &&
              (n.startsWith("Career and all-time coverage begins") ||
                outsideFranchiseEra(n, lead.sample.start_date))
            ) &&
            !(
              shooting?.absence &&
              n ===
                "No attempt minimum was requested. Small samples can lead the ranking."
            ),
        )
        .map((n) => (
          <p className="note" key={n}>
            {cardText(
              observed && n === "Uncertain games may affect the ordered window."
                ? "Which games count could change."
                : displayNote(n),
            )}
          </p>
        ))}
    </>
  );
}
