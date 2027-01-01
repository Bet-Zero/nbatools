import CardNotes from "./CardNotes";
import type { singleLine } from "./answerLine";
import SingleHero, {
  ScopeText,
  FeaturedCount,
  SupportingStats,
} from "./SingleHero";
import { cardText } from "./cardText";

// The same visual hierarchy applies when an answer is a place, a rate
// or a value. Evidence controls remain with the original source row.
type Direct = NonNullable<ReturnType<typeof singleLine>>;
export type SingleFinding = Pick<
  Direct,
  "lead" | "figure" | "end" | "notices" | "context"
> &
  Partial<
    Pick<
      Direct,
      | "heading"
      | "noShots"
      | "basis"
      | "dense"
      | "partial"
      | "focus"
      | "supporting"
      | "detail"
      | "conditions"
      | "dates"
      | "showDates"
      | "basisInSentence"
      | "coverage"
      | "count"
    >
  > & {
    title?: string;
    x: import("./answer").Sample;
    readings: import("react").ComponentProps<typeof SingleHero>["readings"];
  };

export default function SingleAnswer({
  line,
  style,
  notices = line.notices,
}: {
  line: SingleFinding;
  style: string;
  notices?: string[];
}) {
  const {
    x,
    noShots,
    heading,
    readings,
    basis,
    dense,
    partial,
    focus,
    supporting,
    lead,
    figure,
    end,
    context,
    detail,
    conditions,
    dates,
    showDates,
  } = line;
  const coverage = line.coverage?.(
    !!dates && (showDates || style === "Context"),
    style === "Classic",
  );
  const hero = noShots
    ? [noShots]
    : style === "Minimal" && dense
      ? readings.slice(0, 2)
      : readings;
  return (
    <>
      <SingleHero
        who={line.title ?? x.name}
        art={x.art}
        tag={
          noShots?.reason ??
          (style === "Classic" ? (focus ?? heading) : heading)
        }
        readings={hero}
        basis={
          noShots || (style === "Classic" && line.basisInSentence)
            ? undefined
            : basis
        }
      />
      {style === "Classic" ? (
        <p className="matchSummary">
          {cardText(lead)}
          <b>{cardText(figure)}</b>
          {cardText(end)}
        </p>
      ) : (
        context && (
          <p className="matchScope">
            <ScopeText parts={context.split(" · ")} />
          </p>
        )
      )}
      {style !== "Minimal" && <SupportingStats items={supporting} />}
      <FeaturedCount
        shown={
          hero.length +
          (style !== "Minimal" && supporting ? supporting.length : 0)
        }
        total={line.count ?? readings.length}
      />
      {partial && <p className="note">{cardText(partial)}</p>}
      {coverage && <p className="note">{cardText(coverage)}</p>}
      {conditions && <p className="note">{cardText(conditions)}</p>}
      {style === "Context" && detail && (
        <p className="note sampleDetail">{cardText(detail)}</p>
      )}
      {dates && (showDates || style === "Context") && (
        <p className="note">
          {style === "Context" && !showDates && "Games · "}
          {cardText(dates)}
        </p>
      )}
      <CardNotes notes={notices} />
    </>
  );
}
