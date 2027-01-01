import type { NoteSource } from "../../api/notes";
import { displayNote } from "./answerNotes";
import { cardText } from "./cardText";

// The plan chooses which cautions to show. Only raw notes have an
// originating response with matching codes. Composed notes stand alone.
export default function CardNotes({
  notes,
  source,
}: {
  notes: readonly string[];
  source?: NoteSource;
}) {
  return notes.map((n, i) => (
    <p className="note" key={i}>
      {cardText(displayNote(n, source))}
    </p>
  ));
}
