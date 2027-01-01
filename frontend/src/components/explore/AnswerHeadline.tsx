import CardNotes from "./CardNotes";
import EvidenceConflict from "./EvidenceConflict";
import { FrequencyLine } from "./StudyLine";
import { featured } from "./presentation";
import type { GameRequest } from "../../api/search";
import { LinkedAnswer } from "./LinkedAnswer";
import SingleHero, { SupportingStats } from "./SingleHero";
import { cardText } from "./cardText";
import SeriesAnswer from "./SeriesAnswer";
import type { Answer } from "./answer";
import FieldAnswer, {
  ObservedLine,
  SummaryLine,
  GroupRates,
} from "./FieldAnswer";
import SingleAnswer from "./SingleAnswer";
import RankedAnswer from "./RankedAnswer";
import SubjectComparison from "./SubjectComparison";
import { DimensionHeadline } from "./SplitHeadline";

// Board and Research can have different pagination or inspection controls.
// Neither selects a different finding for the same basketball question.
export default function AnswerHeadline({
  answer,
  style,
  apply,
}: {
  apply?: (q: GameRequest) => void;
  answer: Answer;
  style: string;
}) {
  switch (answer.layout) {
    case "conflict":
      return <EvidenceConflict answer={answer} />;
    case "focus":
      return <SingleAnswer line={answer.focus!.line} style={style} />;
    case "frequency": {
      const story = answer.frequency!;
      return (
        <>
          <FrequencyLine
            who={story.displayName}
            story={story}
            rate={story.summaryRate}
            stage={story.source}
            style={style}
            art={answer.rows[0].art}
          />
          <CardNotes source={answer.source} notes={story.notices} />
        </>
      );
    }
    case "provisional": {
      const p = answer.provisional!,
        first = p.samples[0];
      const fields = featured(answer.measures, false, style === "Minimal");
      return (
        <>
          {p.split ? (
            <DimensionHeadline answer={answer} card={style} />
          ) : p.samples.length > 1 ? (
            <SubjectComparison answer={answer} style={style} />
          ) : (
            <SingleHero
              who={first.label}
              art={first.x.art}
              tag={p.tag}
              condition={fields[0].metric === "games" ? undefined : first.count}
              readings={fields.map((m) => ({
                value: first.readings[m.key].value,
                unit: first.readings[m.key].unit,
                wide: true,
              }))}
              basis={p.basis(first.x, fields)}
            />
          )}
          <p className="note matchScope">{cardText(p.scope)}</p>
          {p.histories && (
            <div className="note alternatives" data-card-content>
              {p.histories.lines.map((line) => (
                <div key={line}>{cardText(line)}</div>
              ))}
            </div>
          )}
          <p className="note caution">{cardText(p.warning)}</p>
          <CardNotes source={answer.source} notes={p.notices} />
        </>
      );
    }
    case "linked":
      return <LinkedAnswer answer={answer} style={style} />;
    case "empty": {
      const empty = answer.zero;
      if (empty) {
        const context = empty.contextLog;
        return (
          <>
            {empty.who && empty.art && (
              <SingleHero
                who={empty.who}
                art={empty.art}
                tag={empty.tag}
                readings={[{ value: "0", unit: empty.unit }]}
              />
            )}
            <section className="emptyReply" data-card-content>
              {!empty.who && <h2>{cardText(empty.title)}</h2>}
              <p>
                {cardText(
                  style === "Classic"
                    ? (context && context.sentence) || empty.sentence
                    : empty.compact,
                )}
              </p>
              <CardNotes notes={empty.notices} />
              {!context && apply && (
                <button type="button" onClick={() => apply(empty.next)}>
                  {empty.action}
                </button>
              )}
            </section>
          </>
        );
      }
      const { title, who, finding, scope, notices } = answer.empty!;
      return (
        <>
          <div className="hero researchHero">
            <h4>{finding}</h4>
            {who && <h2>{who}</h2>}
          </div>
          <section className="emptyReply" data-card-content>
            <h2>{title}</h2>
            <p>{scope}</p>
            {notices.map((n) => (
              <p key={n} className="note">
                {n}
              </p>
            ))}
          </section>
        </>
      );
    }
    case "streak": {
      const line = answer.streak!;
      const {
        who,
        art,
        label,
        value,
        unit,
        basis,
        season,
        extra,
        explanation,
        sentence,
        context,
      } = line;
      return (
        <>
          <SingleHero
            who={who}
            art={art}
            tag={label}
            readings={[{ value, unit }]}
            basis={basis}
          />
          {style === "Classic" && sentence ? (
            <p className="matchSummary">{cardText(sentence)}</p>
          ) : (
            <p className="matchScope">{cardText(season)}</p>
          )}
          {extra && <p className="matchSummary">{cardText(extra)}</p>}
          {explanation && <p className="note">{cardText(explanation)}</p>}
          {style === "Context" && context && (
            <p className="note">{cardText(context)}</p>
          )}
          <CardNotes notes={line.notices} />
        </>
      );
    }
    case "inspection": {
      const { x, heading, place, readings, basis, dates, details, notices } =
        answer.inspection!;
      return (
        <>
          <SingleHero
            who={x.name}
            art={x.art}
            tag={heading}
            condition={place}
            readings={readings.slice(0, 3)}
            basis={basis}
          />
          <SupportingStats
            items={readings.slice(3).map((c) => c.value + " " + c.unit)}
          />
          {style === "Classic" && answer.inspection!.sentence ? (
            <p className="matchSummary">
              {cardText(answer.inspection!.sentence)}
            </p>
          ) : (
            <p className="matchScope">{cardText(details)}</p>
          )}
          {dates && style !== "Minimal" && (
            <p className="note">{cardText(dates)}</p>
          )}
          <CardNotes notes={notices} />
        </>
      );
    }
    case "selected":
    case "series":
      return <SeriesAnswer answer={answer} style={style} />;
    case "matched":
    case "ranking":
      return <RankedAnswer answer={answer} style={style} />;
    case "field":
      return <FieldAnswer answer={answer} style={style} />;
    case "league":
      return <SingleAnswer line={answer.league!} style={style} />;
    case "single":
      return <SingleAnswer line={answer.single!} style={style} />;
    case "dimension":
      return <DimensionHeadline answer={answer} card={style} />;
    case "listing":
      if (answer.summary) return <SummaryLine answer={answer} style={style} />;
      if (answer.observed)
        return <ObservedLine answer={answer} style={style} />;
      if (answer.pool) return <GroupRates answer={answer} style={style} />;
      return <SubjectComparison answer={answer} style={style} />;
    case "subjects":
      return <SubjectComparison answer={answer} style={style} />;
  }
}
