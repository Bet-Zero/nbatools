import { isStudy, type Identity, type SearchResult } from "../api/study";
import { studyIdentities, studyTitle } from "../lib/studies";
import type { Question } from "../api/savedQueryTypes";
import type { SearchInput } from "../api/search";
import { budgetError, record, validRequest } from "../lib/answerLink";
import { resolvedCaption } from "../components/guided/question";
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

export function withScope(
  question: Question,
  result: SearchResult,
  focusIdentity?: Identity,
): Question {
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
  // Text with moving dates must be interpreted again. An explicit season
  // can retain the exact ranking, sample and grouping returned by Search.
  const keepPlan = isStudy(q)
    ? q.stages.some(
        (s) =>
          s.rank?.focus_id ||
          (s.kind === "ratings" && s.player_ids) ||
          (s.kind === "summary" && s.count_empty),
      )
    : !!q.split_difference ||
      (q.matchup?.kind === "frequency" && q.group_by === "team");
  const fixed =
    !question.request &&
    keepPlan &&
    sources.every(
      (s) =>
        question.query.replaceAll("–", "-").includes(s.season) &&
        (!s.end_season ||
          question.query.replaceAll("–", "-").includes(s.end_season)),
    ) &&
    !/\b(today|yesterday|now|this|current|last|previous|recent|latest|so far|to date)\b/i.test(
      question.query,
    );
  const caption = fixed
    ? question.query
    : question.request && "view" in result
      ? studyTitle(result.request, studyIdentities(result, focusIdentity))
      : question.request && !("view" in result)
        ? result.complete && inline(result)
          ? splitInfo(result).title.replace("w/o ", "without ")
          : (resolvedCaption(result.request, result.identities) ??
            (result.identities &&
              describeRequest(result.request, result.identities)))
        : undefined;
  return {
    ...(fixed ? questionFor({ request: q }) : question),
    ...(caption &&
    caption.length <= 1024 &&
    (fixed || caption !== question.query)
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

export { questionKey } from "./questionKey";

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
