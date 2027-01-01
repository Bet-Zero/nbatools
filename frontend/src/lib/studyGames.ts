import { coveredSeason, seasonLabel } from "./displayDates";
import { sameFields } from "../api/sameFields";
import type { Game } from "../api/search";
import type {
  StudyResult,
  Support,
  StudyRequest,
  SearchResult,
} from "../api/study";

// An independent source can be opened from a larger comparison. Bound
// stages still depend on the edition and coverage of the other sources.
export function independentSource(request: StudyRequest, view?: string) {
  const s = view && request.stages.find((x) => x.name === view);
  if (s && s.kind === "games" && !s.member && !s.boundary) return s;
}

// When a reader opens a game source from a comparison, the response
// still carries the whole definition. Only the selected stage can supply
// the presentation. A joined, dependent or uncertain sample is not one.
export function openedSource(r: StudyResult) {
  const { stages } = r.request;
  if (
    stages.length < 2 ||
    stages.at(-1)?.name === r.view ||
    r.drill != null ||
    r.support ||
    !r.generation ||
    !r.complete ||
    !r.membership_complete ||
    r.rank_complete === false ||
    r.withheld?.length ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    r.stages?.length !== stages.length
  )
    return;
  const s = independentSource(r.request, r.view);
  if (
    !s ||
    s.opposed ||
    s.shots ||
    s.subtotals?.length ||
    s.grid ||
    s.bands?.length ||
    (s.basis && s.basis !== "game")
  )
    return;
  const index = stages.indexOf(s);
  const m = r.stages[index];
  if (
    !m ||
    m.kind !== "games" ||
    m.name !== r.view ||
    !m.cutoff ||
    m.parents?.length !== 0 ||
    m.period !== s.period ||
    m.groups !== r.group_count ||
    !sameFields(m.keys, s.by?.length ? s.by : [s.subject ?? "player"]) ||
    r.stages.some(
      (row, i) =>
        row.name !== stages[i].name ||
        row.kind !== stages[i].kind ||
        !row.complete ||
        !row.membership_complete ||
        row.rank_complete === false ||
        row.additional_possible_groups ||
        row.excluded?.unresolved,
    )
  )
    return;
  return s;
}

// The edition's overall cutoff may be several seasons later. Retain it
// on the wire for resume and version checks, but label a standalone
// source, its graphic and the corresponding data rows consistently.
export function sourceCutoff(r: SearchResult) {
  if ("view" in r && independentSource(r.request, r.view)) {
    const active = r.stages?.find((s) => s.name === r.view);
    if (active?.cutoff) return active.cutoff;
  }
  return r.cutoff;
}

// A detached headline needs its own boundary. When the same result
// supplies a dated footer or graphic caption, shorten only our own
// season label with that exact date. Preserve other stages and dates.
export function besideCutoff(r: SearchResult) {
  const q =
    "view" in r ? r.request.stages.find((s) => s.name === r.view) : r.request;
  if (!q || !("season" in q) || !q.end_season) return;
  const dated = coveredSeason(q, sourceCutoff(r));
  const plain = seasonLabel(q);
  if (plain !== dated) return (text: string) => text.replaceAll(dated, plain);
}

/** Keep the evidence list intact. Only game navigation collapses multiple
 * events in a final, and only inside their own source stage. */
export function evidenceGames(records: Support[]) {
  const byStage = new Map<string, Map<string, { game: Game; row: number }>>();
  records.forEach(({ game, stage }, row) => {
    if (!game || !/^00[24]\d{7}$/.test(game.game_id)) return;
    const entries = byStage.get(stage) ?? new Map();
    if (!entries.has(game.game_id)) entries.set(game.game_id, { game, row });
    byStage.set(stage, entries);
  });
  const lists = new Map(
    [...byStage].map(([stage, entries]) => [
      stage,
      {
        games: [...entries.values()].map((e) => e.game),
        positions: [...entries.values()].map((e) => e.row),
      },
    ]),
  );
  return ({ game, stage }: Support) => {
    const list = lists.get(stage);
    if (!game || !list) return;
    const first = byStage.get(stage)!.get(game.game_id);
    if (!first) return;
    if (first.game === game) return list;
    // The selected play may highlight a different player in this game.
    const games = list.games.slice();
    games[games.indexOf(first.game)] = game;
    return { ...list, games };
  };
}
