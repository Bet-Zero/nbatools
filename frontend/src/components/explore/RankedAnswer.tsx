import { useCoverageNotice } from "../../hooks/coverage";
import { RoundingDetail } from "./BoardDifference";
import CardNotes from "./CardNotes";
import { useContext, type CSSProperties } from "react";
import { Settings } from "../../hooks/preferences";
import type { Answer } from "./answer";
import { cardText } from "./cardText";
import { MatchArt } from "./Art";
import SingleHero from "./SingleHero";

export default function RankedAnswer({
  answer: a,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const { accent } = useContext(Settings);
  const { entries, tag: heading, notices } = a.matched ?? a.ranking!;
  const coverage = useCoverageNotice(a.source);
  // A rank can be exact in the published sample while league games
  // are still pending. Scope it at the figure, including on a crop.
  const tag =
    coverage && !coverage.atCutoff
      ? heading + " · Recorded games only"
      : heading;
  const { game, tied, story, runner, date } = a.ranking ?? {};
  const warning =
    a.ranking && "cardWarning" in a.ranking
      ? a.ranking.cardWarning
      : a.ranking?.warning;
  const excerpt = a.rankExcerpt;
  const second =
    runner && (style === "Comparison" || (excerpt && style !== "Minimal"));
  const shown = second ? 2 : entries.length;
  const [first] = entries;
  const actor = a.ranking && "actor" in a.ranking ? a.ranking.actor : undefined;
  const classic = style === "Classic" && story;
  const context = a.matched
    ? a.matched.context
    : classic
      ? a.ranking!.classicContext
      : style === "Minimal" && "briefContext" in a.ranking!
        ? a.ranking.briefContext
        : a.ranking!.context;
  function support(item: typeof first) {
    if (!("sides" in item)) return;
    return (
      <div className="changeSides" data-card-content="">
        {item.sides.map(({ title, value, sample, detail, dates }) => (
          <div key={title}>
            <span>{cardText(title)}</span> <b>{cardText(value)}</b>{" "}
            <span>{cardText(sample)}</span>
            {(detail || style === "Context") && (
              <small>
                {cardText(
                  [detail, style === "Context" && dates]
                    .filter(Boolean)
                    .join(" · "),
                )}
              </small>
            )}
          </div>
        ))}
      </div>
    );
  }
  return (
    <>
      {tied === 1 ? (
        <SingleHero
          who={first.x.name}
          art={first.x.art}
          tag={tag}
          condition={
            classic &&
            "conditionInStory" in a.ranking! &&
            a.ranking!.conditionInStory
              ? undefined
              : a.ranking?.condition
          }
          readings={[first]}
          basis={
            game && classic
              ? a.ranking!.credits || undefined
              : classic && "shortBasis" in first && first.shortBasis
                ? first.shortBasis
                : first.basis
          }
        />
      ) : (
        <div
          className="hero boardHero stacked"
          data-focus-field={!!actor || undefined}
          style={
            actor
              ? ({ "--person": accent(actor.art.team) } as CSSProperties)
              : undefined
          }
        >
          {actor && (
            <div className="cardSubject">
              <MatchArt art={actor.art} name={actor.name} />
              <div className="matchIdentity">
                <h2>{actor.name}</h2>
              </div>
            </div>
          )}
          <h4>
            {game ? tag + " · " + tied + " tied" : tag}
            {tied != null &&
              tied > entries.length &&
              " · " + entries.length + " shown"}
          </h4>
          {(a.matched?.condition || a.ranking?.condition) && (
            <small>
              {cardText(a.matched?.condition ?? a.ranking!.condition!)}
            </small>
          )}
          {entries.map((reading) => {
            const { x, value, unit, basis } = reading;
            const group = "group" in reading && reading.group;
            return (
              <div
                key={x.drill}
                className="cardSubject"
                style={
                  !group
                    ? ({ "--person": accent(x.art.team) } as CSSProperties)
                    : undefined
                }
              >
                {!group && <MatchArt art={x.art} name={x.name} />}
                <div className="matchIdentity">
                  <h2>{group || x.name}</h2>
                  {"figure" in reading && (
                    <div className="rankFigure">
                      <b>{cardText(reading.figure)}</b>
                      {reading.volume && (
                        <small>{cardText(reading.volume)}</small>
                      )}
                    </div>
                  )}
                  {!!basis && (
                    <small>{cardText(basis.replaceAll("\n", " · "))}</small>
                  )}
                  {style === "Context" &&
                    "dates" in reading &&
                    reading.dates && <small>{cardText(reading.dates)}</small>}
                </div>
                <div className="heroValue stackedRankValue">
                  <strong>{value}</strong> <span>{unit}</span>
                </div>
                {support(reading)}
              </div>
            );
          })}
        </div>
      )}
      {tied === 1 && support(first)}
      {classic && <p className="matchSummary">{cardText(story)}</p>}
      {a.ranking && "precision" in a.ranking && a.ranking.precision && (
        <RoundingDetail
          note={a.ranking.precision.summary}
          lines={a.ranking.precision.lines}
        />
      )}
      {second && <p className="note">Second · {cardText(runner)}</p>}
      {context && (
        <p className="matchScope">
          {cardText(context)}
          {excerpt && excerpt > shown && " · " + shown + " shown on card"}
        </p>
      )}
      {!game && date && tied === 1 && style === "Context" && (
        <p className="note">{cardText(date)}</p>
      )}
      {style === "Context" &&
        a.ranking &&
        "participation" in a.ranking &&
        a.ranking.participation && (
          <p className="note">{cardText(a.ranking.participation)}</p>
        )}
      {warning && <p className="note">{cardText(warning)}</p>}
      <CardNotes source={a.source} notes={notices} />
    </>
  );
}
