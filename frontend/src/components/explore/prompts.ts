import type { GameRequest } from "../../api/search";
import type { ResolvedRequest } from "../../api/study";
import { validRequest } from "../../lib/answerLink";
import { questionKey } from "../../storage/question";
import { resultFilter, venueFilter, splitDimension } from "./split";
import type { Change } from "./refine";

// Shortcuts offer a change to the current sample. Never suggest a no-op,
// including a filter applied within the window of a multi-stage study.
export function suggestionsFor<Q extends ResolvedRequest>(
  q: Q,
  examples: string[],
  changes: (text: string) => Change<Q>[],
) {
  const key = (request: Q) => questionKey({ query: "", request });
  const seen = new Set([key(q)]);
  const suggestions: string[] = [];
  for (const text of examples) {
    const choices = changes(text);
    if (
      !choices.length ||
      choices.some(
        ({ request }) => !validRequest(request) || seen.has(key(request)),
      )
    )
      continue;
    suggestions.push(text);
    for (const { request } of choices) seen.add(key(request));
    if (suggestions.length === 3) break;
  }
  return suggestions;
}

export function gamePrompts(q: GameRequest) {
  const result = resultFilter(q);
  const by = splitDimension(q);
  const outcome =
    by === "outcome"
      ? []
      : result
        ? ["All games", result === "W" ? "In losses" : "In wins"]
        : ["In wins"];
  const venue =
    by === "venue"
      ? []
      : [venueFilter(q) === "away" ? "Home games" : "Road games"];
  const measure = q.metric === "ast" ? "PPG" : "APG";
  const metric = q.rank
    ? "Rank by " + measure
    : q.analysis
      ? "Add " + measure
      : measure + " instead";
  const hasFloor =
    !!q.min_attempts || q.minimum > 1 || q.analysis?.minimums.length;
  return [
    ...outcome.slice(0, 1),
    ...(q.rank ? [metric] : ["Compare last season"]),
    ...(hasFloor ? ["Remove the minimum"] : []),
    ...outcome.slice(1),
    ...(!q.rank ? [metric] : []),
    ...venue,
    "Last 10 games",
    "Last season",
  ];
}
