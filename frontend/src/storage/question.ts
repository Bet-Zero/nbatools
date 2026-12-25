import { isStudy, type SearchResult } from "../api/study";
import { studyTitle } from "../lib/studies";
import type { Question } from "../api/savedQueryTypes";
import type { SearchInput } from "../api/search";
import { budgetError, record, validRequest } from "../lib/answerLink";
import { inline, splitInfo } from "../components/explore/split";
import { describeRequest } from "../lib/search";

export function questionFor(input: SearchInput): Question {
  if ("query" in input) return { query: input.query };
  return {
    query: isStudy(input.request)
      ? studyTitle(input.request)
      : describeRequest(input.request),
    request: input.request,
  };
}

export function withScope(question: Question, result: SearchResult): Question {
  const q = result.request;
  const sources = isStudy(q)
    ? q.stages.filter((s) => s.kind === "games" || s.kind === "ratings")
    : [q];
  const seasons = sources.map(
    (s) =>
      s.season +
      ("end_season" in s && s.end_season ? "–" + s.end_season : "") +
      " " +
      s.season_type,
  );
  const caption =
    question.request && !("view" in result) && result.identities
      ? result.complete && inline(result)
        ? splitInfo(result).title.replace("w/o ", "without ")
        : describeRequest(result.request, result.identities)
      : undefined;
  return {
    ...question,
    ...(caption && caption.length <= 1024 && caption !== question.query
      ? { caption }
      : {}),
    lastScope: [...new Set(seasons), "through " + result.cutoff].join(" · "),
  };
}

export function parseQuestion(value: unknown): Question | null {
  if (!record(value)) return null;
  const previous =
    typeof value.lastScope === "string" && value.lastScope.length <= 512
      ? { lastScope: value.lastScope }
      : {};
  if (value.request !== undefined) {
    return validRequest(value.request) &&
      !budgetError({ request: value.request })
      ? {
          ...questionFor({ request: value.request }),
          ...previous,
          ...(typeof value.caption === "string" &&
          value.caption.trim() &&
          value.caption.length <= 1024
            ? { caption: value.caption }
            : {}),
        }
      : null;
  }
  if (
    typeof value.query !== "string" ||
    !value.query.trim() ||
    value.query.length > 8192
  )
    return null;
  return {
    query: value.query,
    ...previous,
  };
}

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

/** Only remove a repeated season when it appears at the very end of the
 * question. Relative dates and conditions stay in the text that is rerun. */
export function localTitle(q: Question) {
  const text = q.caption || q.query;
  const season = q.lastScope?.match(/^(\d{4})-(\d{2}) /);
  if (!season) return text;
  return text.replace(
    new RegExp("(?: · | in )" + season[1] + "[-–]" + season[2] + "$"),
    "",
  );
}
export function localScope(q: Question) {
  return q.lastScope
    ?.replace(/ · through [0-9-]+$/, "")
    .replace(/(\d{4})-(\d{2}) /g, "$1–$2 · ");
}
