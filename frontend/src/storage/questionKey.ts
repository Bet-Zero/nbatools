import type { Question } from "../api/savedQueryTypes";
import { record } from "../lib/answerLink";

/** Object property order (e.g. an older backup) isn't part of a definition.
 * Array order and the distinction between relative and fixed work are. */
export function questionKey(q: Question) {
  if (!q.request)
    return "english " + q.query.trim().replace(/\s+/g, " ").toLowerCase();
  return JSON.stringify(q.request, (_, value: unknown) =>
    record(value)
      ? Object.fromEntries(
          Object.keys(value)
            .sort()
            .map((k) => [k, value[k]]),
        )
      : value,
  );
}
