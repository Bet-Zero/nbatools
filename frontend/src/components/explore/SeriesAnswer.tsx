import CardNotes from "./CardNotes";
import type { Answer } from "./answer";
import SingleHero from "./SingleHero";
import { cardText } from "./cardText";

export default function SeriesAnswer({
  answer: a,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const point = a.selected;
  if (point) {
    return (
      <>
        <SingleHero
          who={point.who}
          art={point.art}
          tag={point.heading}
          readings={
            point.credits
              ? point.readings.slice(0, 1)
              : point.readings.slice(0, 3)
          }
          basis={[point.credits, point.measure.basis]
            .filter(Boolean)
            .join("\n")}
        />
        {style === "Classic" && point.readings.length === 1 && (
          <p className="matchSummary">{cardText(point.sentence)}</p>
        )}
        <p className={style === "Classic" ? "note" : undefined}>
          {cardText(point.detail)}
        </p>
        <CardNotes source={a.source} notes={point.notices} />
      </>
    );
  }
  const series = a.series!;
  const { summary: finding, multi } = series;
  if (multi) {
    const describe = style === "Classic" && multi.sentence;
    return (
      <>
        <SingleHero
          who={series.who}
          art={series.art}
          tag={multi.heading}
          readings={multi.readings.slice(0, 3)}
          basis={
            multi.readings.length > 3
              ? "Showing 3 of " + multi.readings.length + " measures"
              : undefined
          }
        />
        {describe ? (
          <>
            <p className="matchSummary">{cardText(describe)}</p>
            <p className="note">{cardText(multi.detail)}</p>
          </>
        ) : (
          <p>{cardText(series.detail)}</p>
        )}
        <CardNotes source={a.source} notes={series.notices} />
      </>
    );
  }
  const classic = finding && style === "Classic";
  const { preview } = series;
  const examples = finding?.examples.length ? finding.examples : preview;
  const tag = preview.length ? series.label + " · Examples" : finding?.heading;
  const basis =
    (examples.length === 1 && examples[0].makes) ||
    (!classic && finding?.rateBasis) ||
    (finding?.summary.basis
      ? (examples.length ? "Overall · " : "") + finding.summary.basis
      : undefined) ||
    (style === "Context" && finding?.total ? finding.total : undefined) ||
    (!classic && examples.length && finding
      ? "Overall · " + finding.summary.value + " " + finding.summary.unit
      : undefined);
  return (
    <>
      <SingleHero
        who={series.who}
        art={series.art}
        tag={tag}
        readings={examples.length || !finding ? examples : [finding.summary]}
        basis={basis}
      />
      {classic ? (
        <>
          <p className="matchSummary">{cardText(finding.sentence)}</p>
          <p className="note">{cardText(finding.detail)}</p>
        </>
      ) : (
        <p>{cardText(series.detail)}</p>
      )}
      <CardNotes source={a.source} notes={series.notices} />
    </>
  );
}
