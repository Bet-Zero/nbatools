import CardNotes from "./CardNotes";
import { sampleClubs } from "../../lib/artworkEras";
import { PeriodLine } from "./FieldAnswer";
import type { Sample } from "./answer";
import { attemptsLabel } from "./linePhrase";
import { ratingScope } from "./ratingTerms";
import { ratingNotes } from "./seasonRating";
import { performanceLabel } from "./performance";
import { ComparisonScale } from "./ComparisonScale";
import { ScopeText, FeaturedCount } from "./SingleHero";
import { creditLabel } from "./outcome";
import { barDomain, scaleValue } from "../../lib/quantities";
import { Fragment, useContext, type CSSProperties } from "react";
import { Settings } from "../../hooks/preferences";
import { amount, plural, elapsedMinutes } from "../../lib/resultDisplay";
import { dateSpan } from "../../lib/displayDates";
import { sampleBasis, shotLine } from "./linePhrase";
import { type Answer } from "./answer";

import { scopeParts, qualifyFirst } from "./answerScope";
import { MatchArt } from "./Art";
import { BoardDifference, Rounding } from "./BoardDifference";
import { cardText } from "./cardText";
import { featured, featuredSubjects } from "./presentation";

import "./boardHeadline.css";

export default function SubjectComparison({
  answer: a,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const { accent } = useContext(Settings);
  const { ordered, measures, subject, provisional, listing, court } = a;
  const { rows, overview, few, notes } = featuredSubjects(
    a,
    style === "Minimal",
  );
  const text = (x: (typeof rows)[number], key: string) => {
    const item = provisional?.get(x)?.readings[key];
    if (court && x.values[key].noAttempts) return x.values[key].noAttempts!;
    return item?.unbounded && x.values[key].raw == null
      ? "—"
      : (item?.value ?? x.values[key].text);
  };
  const focus = listing?.featured ?? measures;
  const columns = featured(focus, true, style === "Minimal"),
    [primary] = columns;
  const long = columns.some(
    (c) =>
      c.label.length > 11 ||
      !!c.perMinutes ||
      !!c.combination ||
      rows.some((x) => text(x, c.key).length > 5),
  );
  const intervals =
    provisional?.ranges &&
    columns.some((c) => rows.some((x) => text(x, c.key).length > 9));
  const club = rows[0].art.team;
  // Repeated games, windows or scoring ranges can have the same subject.
  // A teammate's accent belongs to the person, not the second visible row.
  const alternate =
    club && rows.every((x) => x.art.team === club)
      ? rows.find((x) => x.id != null && x.id !== rows[0].id)?.id
      : undefined;
  const splits = listing?.splits;
  const pair =
    (!listing ||
      (court && !court.ranked && a.subjects && !court.frame?.rotation)) &&
    ordered.length === 2;
  const sentence =
    (style === "Classic" || primary.extreme || primary.rating) &&
    a.comparisonLine;
  const values = (overview ? ordered : rows)
    .map((x) => x.values[primary.key].raw)
    .filter((n): n is number => n != null);
  const domain = barDomain(values, primary.basis);
  const { low, high } = domain;
  const scaled =
    !provisional &&
    !a.subset &&
    !a.records &&
    style === "Comparison" &&
    values.length > 1 &&
    values.length === (overview ? ordered : rows).length &&
    high > low;
  const scale = (n: number) => scaleValue(n, primary.basis, primary.rateDigits);
  const noShots = !listing && !a.period && a.noShots;
  const events = primary.metric === "frequency";
  const counts = (primary.metric === "games" || events) && columns.length === 1;
  const rating = primary.rating && ratingScope(a);
  const title = a.grouped?.title ?? (events ? listing?.heading : undefined);
  const scope = !provisional && (
    <p className="note matchScope">
      {title && <strong className="groupTitle">{cardText(title)}</strong>}
      <ScopeText
        parts={
          court?.frame?.scope ??
          listing?.scope ?? [
            ...scopeParts(a, counts && a.steps.length ? "season" : "all"),
            ...(rating ? [rating] : []),
          ]
        }
      />
    </p>
  );
  const earlyScope =
    !!listing || (!counts && (!pair || qualifyFirst(a, columns.length)));
  if (a.grouped && listing && splits) {
    const grouped = a.grouped;
    const selected = columns.slice(0, 2);
    const cells = selected.map((c) => ({
      key: c.key,
      label: c.label,
      read: (x: Sample) => {
        const v = x.values[c.key];
        return {
          value: v.noAttempts ?? v.text,
          detail: v.noAttempts
            ? undefined
            : attemptsLabel(x, c) ||
              (c.quotient && v.inputs?.join("/")) ||
              undefined,
        };
      },
    }));
    const gp = !selected.some((c) => c.metric === "games");
    const all = ordered.map((x) => x.values[primary.key].raw);
    const scaleAll =
      style === "Comparison" &&
      all.every((n): n is number => n != null && Number.isFinite(n)) &&
      barDomain(all, primary.basis);
    const domain = scaleAll && scaleAll.high > scaleAll.low && scaleAll;
    const small = gp && ordered.some((x) => x.games! < 5);
    return (
      <>
        {scope}
        <div
          className="hero boardHero stacked groupedSubjects"
          data-aligned={
            (gp &&
              cells.length === 1 &&
              primary.label.length <= 10 &&
              grouped.clusters.every((g) =>
                g.rows.every(
                  (v) =>
                    v.label.length <= 10 && text(v.x, primary.key).length <= 7,
                ),
              )) ||
            undefined
          }
        >
          {grouped.clusters.map(({ id, name, art, range, rows }, index) => {
            const alt =
              index === 1 &&
              !!art.team &&
              grouped.clusters[0].art.team === art.team;
            return (
              <div
                key={id}
                className="cardSubject"
                style={{ "--person": accent(art.team, alt) } as CSSProperties}
              >
                <MatchArt art={art} name={name} alternate={alt} />
                <div className="matchIdentity">
                  <h2>{name}</h2>
                  {style === "Context" && range && (
                    <small>{cardText(range)}</small>
                  )}
                </div>
                <div className="researchHero sampleLines">
                  <PeriodLine
                    heading={name + " · " + listing.heading}
                    caption={grouped.heading}
                    columns={cells}
                    shown={rows}
                    gp={gp}
                    bar={(x, key) =>
                      key === primary.key && domain ? (
                        <ComparisonScale
                          value={x.values[key].raw!}
                          domain={domain}
                        />
                      ) : null
                    }
                  />
                </div>
              </div>
            );
          })}
          {domain && (
            <small className="scale">
              {primary.label} · Common scale {scale(domain.low)} to{" "}
              {scale(domain.high)}
            </small>
          )}
        </div>
        {style === "Classic" && (grouped.summary || a.period) && (
          <p className="matchSummary">
            {cardText(grouped.summary ?? splits.guide)}
          </p>
        )}
        {small && (
          <p className="note">
            Small sample · Some results use fewer than five games.
          </p>
        )}
        <FeaturedCount shown={selected.length} total={focus.length} />
        <CardNotes source={a.source} notes={rating ? ratingNotes(a) : notes} />
      </>
    );
  }
  return (
    <>
      {earlyScope && scope}
      <div
        className={"hero boardHero " + (pair ? "paired" : "stacked")}
        data-long={(pair && long) || undefined}
        data-intervals={intervals || undefined}
      >
        {primary.extreme && !court && <h4>Single-game {primary.extreme}s</h4>}
        {provisional && <h4>{provisional.tag}</h4>}
        {a.absence && <h4>Partial comparison</h4>}
        {!listing &&
          !provisional &&
          (a.lists || (counts && a.steps.length > 0)) && (
            <h4>
              {cardText(
                [
                  a.lists && "Game logs",
                  ...(counts ? scopeParts(a, "sample") : []),
                ]
                  .filter(Boolean)
                  .join(" · "),
              )}
            </h4>
          )}
        {pair && !provisional && !a.subset && !alternate && (
          <span className="versus" aria-hidden="true">
            VS
          </span>
        )}
        {rows.map((x) => {
          const v = x.values[primary.key],
            part = provisional?.get(x),
            shots = !provisional ? shotLine(x, columns) : undefined,
            basis = provisional
              ? provisional.basis(x, columns)
              : !shots && sampleBasis(x, columns);
          const trials = v.trials && v.trials + " games";
          const inlineTotal =
            events && primary.basis === "count" && !v.uncertain;
          const bar =
            scaled && v.raw != null ? (
              <ComparisonScale value={v.raw} domain={domain} />
            ) : null;
          const cell = court?.data?.get(x.drill);
          const who = cell?.who ?? x.name;
          const art = cell?.art ?? x.art;
          const group = court?.frame?.lineup;
          const codes =
            "sample" in x.row ? sampleClubs(x.row).join("/") : x.art.team;
          const clock =
            court?.frame?.rotation &&
            primary.metric === "minutes" &&
            primary.basis === "total" &&
            v.raw != null
              ? elapsedMinutes(v.raw)
              : undefined;
          const alt =
            (!listing || !!court) && alternate != null && x.id === alternate;
          return (
            <div
              className="cardSubject"
              data-spacious={
                group || !!clock || (events && v.uncertain) || undefined
              }
              key={x.drill}
              style={{ "--person": accent(art.team, alt) } as CSSProperties}
            >
              {(!court?.frame?.aggregate || art.person || art.team) && (
                <MatchArt art={art} name={who} alternate={alt} large={pair} />
              )}
              <div className="matchIdentity">
                <h2>
                  {court?.ranked && x.row.rank && (
                    <span className="place">#{x.row.rank} </span>
                  )}
                  {who}
                </h2>
                {trials && !inlineTotal ? (
                  <small>{cardText(trials)}</small>
                ) : cell ? (
                  <small>
                    {[cell.part, !counts && cell.count]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                ) : (
                  (splits || (!counts && !noShots)) && (
                    <small>
                      {splits && <span>{splits.parts.get(x.drill)}</span>}
                      {splits && !counts && " · "}
                      {!counts &&
                        codes &&
                        subject !== "team" &&
                        !splits &&
                        codes + " · "}
                      {!counts && (
                        <span>
                          {part?.count ??
                            (a.period || columns.length > 1
                              ? plural(x.games!, "game")
                              : amount(x.games) + " GP")}
                        </span>
                      )}
                    </small>
                  )
                )}
              </div>
              {a.records ? (
                <div className="heroValue wideValue">
                  <strong>{a.records.get(x.drill)!.value}</strong>{" "}
                  <span>{a.records.get(x.drill)!.unit}</span>
                </div>
              ) : noShots ? (
                <div className="heroValue">
                  <strong>{amount(x.games!)}</strong>{" "}
                  <span>{x.games === 1 ? "game" : "games"}</span>
                </div>
              ) : columns.length === 1 ? (
                <div
                  className="heroValue"
                  data-range={(part && long) || undefined}
                >
                  <strong
                    className={
                      (!part || part.readings[primary.key].unbounded) &&
                      v.raw == null
                        ? "wordValue"
                        : undefined
                    }
                  >
                    {court && v.noAttempts
                      ? primary.label + " · " + v.noAttempts
                      : (clock ?? text(x, primary.key))}
                  </strong>{" "}
                  <span>
                    {events
                      ? inlineTotal
                        ? trials
                        : ""
                      : clock || (court && v.noAttempts)
                        ? ""
                        : primary.metric === "games" && x.games === 1
                          ? primary.label.replace(/s$/, "")
                          : (part?.readings[primary.key].unit ??
                            creditLabel(primary, v))}
                  </span>
                </div>
              ) : (
                <div
                  className="multi singleStats"
                  data-shots={!!shots || undefined}
                  data-size={columns.length}
                  data-wide={long || !!provisional || undefined}
                >
                  {columns.map((c) => (
                    <Fragment key={c.key}>
                      <b>
                        <span>{text(x, c.key)}</span>{" "}
                        {part?.readings[c.key].unit ??
                          creditLabel(c, x.values[c.key])}
                        {shots && (
                          <>
                            {" "}
                            <small title="Made / attempted">
                              {shots.get(c.key)}
                            </small>
                          </>
                        )}
                      </b>
                      {c === primary && bar}
                    </Fragment>
                  ))}
                </div>
              )}
              {columns.length === 1 && bar}
              {primary.extreme && x.performance && (
                <small className="shotBasis">
                  {cardText(performanceLabel(x)!)}
                </small>
              )}
              {noShots && <small className="shotBasis">{noShots.reason}</small>}
              {!noShots &&
                basis &&
                !(court && v.noAttempts && columns.length === 1) && (
                  <small className="shotBasis">{cardText(basis)}</small>
                )}
              {style === "Context" &&
                x.dates &&
                !provisional &&
                !(court && a.by.includes("game")) && (
                  <small>{cardText(dateSpan(...x.dates))}</small>
                )}
            </div>
          );
        })}
        {scaled && (
          <small className="scale">
            {primary.basis === "record" ? "Win %" : primary.label} · Common
            scale {scale(low)} to {scale(high)}
            {listing && rows.length < a.source.group_count && " for rows shown"}
          </small>
        )}
      </div>
      {!court && !!few.length && !counts && (
        <p className="note">
          Small sample ·{" "}
          {few.every((x) => x.games === 1)
            ? "Only one game"
            : "Fewer than five games"}{" "}
          for{" "}
          {splits
            ? few.length === rows.length
              ? "each split shown"
              : "some splits shown"
            : few.map((x) => x.name).join(" and ")}
          .
        </p>
      )}
      {overview && <p className="note">{cardText(overview)}</p>}
      {a.absence && (
        <p className="matchSummary">{cardText(a.absence.notice)}</p>
      )}
      {listing ? (
        <>
          {style === "Classic" && splits?.guide && (
            <p className="matchSummary">{cardText(splits.guide)}</p>
          )}
          {listing.line(rows.length) && (
            <p className={splits ? "note" : "matchSummary"}>
              {cardText(listing.line(rows.length))}
            </p>
          )}
        </>
      ) : sentence && !provisional && !a.records ? (
        <>
          <p className="matchSummary">
            {cardText(sentence.lead)}
            <b>{cardText(sentence.first)}</b>
            {cardText(sentence.join)}
            {sentence.second && <b>{cardText(sentence.second)}</b>}
            {cardText(sentence.end)}
          </p>
          {sentence.rounding && (
            <Rounding gaps={columns.map((c) => a.gaps.get(c.key))} />
          )}
        </>
      ) : (
        !provisional &&
        !a.records && (
          <BoardDifference
            answer={a}
            shown={rows.length}
            measures={
              pair &&
              (style === "Minimal" ||
                (style === "Classic" &&
                  columns.some((c) => !a.gaps.has(c.key))))
                ? [primary]
                : columns
            }
          />
        )
      )}
      {!a.records && (
        <FeaturedCount shown={columns.length} total={focus.length} />
      )}
      {!earlyScope && scope}
      {!!court?.frame?.details.length && (
        <p className="note matchScope">
          <ScopeText parts={court.frame.details} />
        </p>
      )}
      <CardNotes
        source={a.source}
        notes={
          court?.notes ??
          (rating ? ratingNotes({ ...a, notices: notes }) : notes)
        }
      />
    </>
  );
}
