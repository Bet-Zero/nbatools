import type { Game } from "../api/search";
import type { Support } from "../api/study";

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
