import { tagged } from "./notes";
import { perSubject } from "../lib/search";
import { questionKey } from "../storage/questionKey";
import type {
  GameRequest,
  GameResult,
  SearchInput,
  SearchPage,
} from "./search";
import type { SearchResult } from "./study";

// Only reuse the original, complete, first page of a fixed definition.
// Cache entries are private to this tab, never saved in browser storage.
const recent = new Map<string, { at: number; result: GameResult }>();
// A column switch does not restart the server response's lifetime or
// allocate another cache entry. Weak keys never keep history views alive.
const origins = new WeakMap<GameResult, string>();
const maxAge = 90_000;
const key = (request: GameRequest, size: number) =>
  size + ":" + questionKey({ query: "", request });
export function clearAnswers() {
  recent.clear();
}
function initial(page: SearchPage) {
  return (
    !page.offset &&
    page.drill == null &&
    !page.view &&
    !page.order_by &&
    !page.pair_logs
  );
}
export function rememberAnswer(page: SearchInput, result: SearchResult) {
  if (
    (!("query" in page) && !initial(page)) ||
    "view" in result ||
    !verified(result) ||
    (result.counterpart && !verified(result.counterpart)) ||
    JSON.stringify(result).length > 64000
  )
    return;
  // English must always be interpreted on a new search. Its already
  // resolved stat line can still support a pinned edit of this answer.
  const english = "query" in page;
  if (
    english &&
    (result.request.calculation !== "average" ||
      result.request.rank ||
      result.request.analysis ||
      result.rows.length !== 1 ||
      !Object.hasOwn(perGame, result.request.metric) ||
      hasQualifications(result))
  )
    return;
  const id = (english ? "line:" : "") + key(result.request, result.page_size);
  origins.set(result, id);
  recent.delete(id);
  recent.set(id, { at: Date.now(), result: structuredClone(result) });
  if (recent.size > 8) recent.delete(recent.keys().next().value!);
}
function verified(r: GameResult) {
  return (
    r.complete === true &&
    Array.isArray(r.notes) &&
    !!r.generation &&
    !!r.cutoff &&
    !r.context_only &&
    !r.offset &&
    !r.has_more &&
    r.drill == null &&
    r.rows.length === r.group_count &&
    r.membership_complete !== false &&
    r.rank_complete !== false &&
    !r.additional_possible_groups &&
    !r.possible_entrants?.length &&
    !r.rows.some((row) => Array.isArray(row.value))
  );
}

const perGame = {
  pts: "PPG",
  reb: "RPG",
  ast: "APG",
  blk: "BPG",
  stl: "SPG",
  tov: "TOV/G",
};
type PerGame = keyof typeof perGame;

function hasQualifications(r: GameResult) {
  // A structured edit already states its competition. The preview's
  // default notice is the only language-specific note safe to omit.
  return r.notes.some(
    (n) =>
      !tagged(r, n, "default_regular") ||
      r.request.season_type !== "Regular Season",
  );
}

// Pick a different column of an engine-supplied stat line. Never derive
// statistics from displayed numbers or reconstruct a missing sample.
function column(r: GameResult, metric: PerGame): GameResult | undefined {
  const q = r.request,
    row = r.rows[0];
  const id = q.subject === "team" ? q.team_ids : q.player_ids;
  if (
    q.calculation !== "average" ||
    !Object.hasOwn(perGame, q.metric) ||
    !q.subject ||
    !perSubject(q) ||
    id?.length !== 1 ||
    q.minimum !== 1 ||
    q.min_attempts ||
    q.rank ||
    q.limit ||
    q.analysis ||
    q.sequence ||
    q.split_by_player ||
    q.period ||
    q.end_season ||
    q.matchup ||
    (q.basis && q.basis !== "game") ||
    r.comparison ||
    hasQualifications(r) ||
    r.rows.length !== 1 ||
    row.sample_definition ||
    row.values ||
    row.evidence ||
    row.rate_inputs ||
    (q.subject === "team" ? row.team_id : row.player_id) !== id[0] ||
    row.sample.performances !== row.game_ids.length ||
    !row.game_ids.length ||
    row.value !== row.line?.[q.metric] ||
    row.answer_value !== row.value
  )
    return;
  const average = row.line?.[metric],
    total = row.sample.totals?.[metric];
  if (
    average == null ||
    !Number.isFinite(average) ||
    total == null ||
    !Number.isSafeInteger(total) ||
    [r.matched, r.qualified, row.sample].some(
      (s) =>
        s.performances !== row.sample.performances ||
        s.numerator != null ||
        s.denominator != null ||
        s.average !== row.value ||
        s.totals?.[metric] !== total,
    )
  )
    return;
  const counterpart = r.counterpart && column(r.counterpart, metric);
  if (
    r.counterpart &&
    (!counterpart ||
      counterpart.cutoff !== r.cutoff ||
      counterpart.generation !== r.generation)
  )
    return;
  const difference = r.differences?.[metric];
  if (counterpart && (difference == null || !Number.isFinite(difference)))
    return;
  if (r.differences && !counterpart) return;
  return {
    ...r,
    request: { ...q, metric },
    unit: perGame[metric],
    notes: [],
    note_info: [],
    matched: { ...r.matched, average, total },
    qualified: { ...r.qualified, average, total },
    rows: [
      {
        ...row,
        sample: { ...row.sample, average, total },
        value: average,
        answer_value: average,
      },
    ],
    ...(counterpart && {
      counterpart,
      differences: { ...r.differences, primary: difference! },
    }),
  };
}

export function cachedAnswer(
  page: SearchInput,
  size: number,
  from?: SearchResult,
) {
  if ("query" in page || !initial(page) || "stages" in page.request) return;
  const request = page.request;
  const hit = recent.get(key(request, size));
  const fresh = (entry: typeof hit) =>
    entry && Date.now() >= entry.at && Date.now() - entry.at < maxAge;
  if (
    hit &&
    fresh(hit) &&
    (!page.generation || page.generation === hit.result.generation)
  )
    return structuredClone(hit.result);

  // Re-selection is restricted to the current, recently verified answer.
  // Quick edit may spell an absent participant split as explicit null.
  if (
    !from ||
    "view" in from ||
    !verified(from) ||
    hasQualifications(from) ||
    !page.generation ||
    page.generation !== from.generation ||
    from.page_size !== size ||
    request.metric === from.request.metric ||
    !Object.hasOwn(perGame, request.metric)
  )
    return;
  const source = origins.get(from) ?? key(from.request, size);
  const prior = recent.get(source);
  if (
    !prior ||
    !fresh(prior) ||
    prior.result.generation !== from.generation ||
    prior.result.cutoff !== from.cutoff
  )
    return;
  const proposed = { ...request, metric: from.request.metric };
  if (
    proposed.split_by_player == null &&
    from.request.split_by_player === undefined
  )
    delete proposed.split_by_player;
  if (key(proposed, size) !== key(from.request, size)) return;
  const selected = column(prior.result, request.metric as PerGame);
  if (selected) {
    const copy = structuredClone(selected);
    origins.set(copy, source);
    return copy;
  }
}
