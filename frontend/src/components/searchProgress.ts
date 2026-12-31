import type { SearchInput } from "../api/search";
import { isStudy, type ResolvedRequest } from "../api/study";
import { keyFor } from "../lib/statLines";
import { splitTitle } from "./explore/split";

/** A metric label alone would misrepresent a count, streak or grouped study. */
export function statLabel(q: ResolvedRequest) {
  if (
    isStudy(q) ||
    q.matchup ||
    q.sequence ||
    (!q.analysis &&
      q.calculation !== "record" &&
      !keyFor(q.metric, q.calculation))
  )
    return;
  const title = splitTitle(q);
  return title && title.length <= 36 ? title : undefined;
}
export function changedStat(page: SearchInput, prior: ResolvedRequest) {
  if (!("request" in page) || page.drill != null || page.view) return;
  const next = statLabel(page.request);
  return next !== statLabel(prior) ? next : undefined;
}
