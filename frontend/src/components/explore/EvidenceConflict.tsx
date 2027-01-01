import CardNotes from "./CardNotes";
import type { Answer } from "./answer";
import { scopeParts } from "./answerScope";
import { cardText } from "./cardText";

export default function EvidenceConflict({ answer }: { answer: Answer }) {
  return (
    <>
      <h2 data-card-content="">
        {answer.rankingBy
          ? cardText(answer.rankingBy.measure.label) + " · Ranking unavailable"
          : "Sample unavailable"}
      </h2>
      <p className="note matchScope">
        {cardText(scopeParts(answer).join(" · "))}
      </p>
      <p className="note caution">{answer.evidenceWarning}</p>
      <CardNotes source={answer.source} notes={answer.notices} />
    </>
  );
}
