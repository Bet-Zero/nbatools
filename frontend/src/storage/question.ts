import { isStudy } from "../api/study";
import { studyTitle } from "../lib/studies";
import type { Question } from "../api/savedQueryTypes";
import type { SearchInput } from "../api/search";
import { budgetError, record, validRequest } from "../lib/answerLink";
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

export function parseQuestion(value: unknown): Question | null {
  if (!record(value)) return null;
  if (value.request !== undefined) {
    return validRequest(value.request) &&
      !budgetError({ request: value.request })
      ? questionFor({ request: value.request })
      : null;
  }
  if (
    typeof value.query !== "string" ||
    !value.query.trim() ||
    value.query.length > 8192
  )
    return null;
  return { query: value.query };
}
