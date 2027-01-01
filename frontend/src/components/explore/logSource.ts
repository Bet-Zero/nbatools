import { openedSource } from "../../lib/studyGames";
import { shortDate } from "../../lib/displayDates";
import type { Grid } from "./image";
import type { Game, GameResult } from "../../api/search";
import type { StudyResult, PeriodScope } from "../../api/study";
import type { PlotSource } from "./useSampleEvidence";
import { logColumns } from "./logColumns";
import { artSeason } from "../../lib/artwork";
import {
  boxSide,
  defaultLog,
  type LogView,
  type SampleRow,
  orderedGames,
  finalScore,
  logMetric,
} from "./logs";

export function logSource(
  item: SampleRow,
  full: Game[],
  view: LogView = defaultLog,
  filtered = false,
  columns?: string[],
) {
  const layout = logColumns(
    item.result,
    full,
    logMetric(item.result),
    columns,
    view.sort,
  );
  const { games, ...table } = logGrid(
    item.result.request,
    item.label,
    full,
    layout,
    view,
    filtered,
  );
  return { ...table, data: gameData(item, games) };
}

type LogScope = Pick<GameResult["request"], "season" | "end_season"> & {
  period?: PeriodScope | null;
};
function logGrid(
  request: LogScope,
  label: string,
  full: Game[],
  layout: ReturnType<typeof logColumns>,
  view: LogView,
  filtered: boolean,
) {
  const stats = layout.keys;
  const games = orderedGames(
    full,
    filtered ? view : { ...view, venue: "" },
    layout.sortValue,
  );
  const qualifier = filtered
    ? " · " + view.venue + " only (" + games.length + " of " + full.length + ")"
    : "";
  const sorted =
    " · " +
    (stats.includes(view.sort) ? layout.field(view.sort).title : view.sort) +
    (view.asc ? " ascending" : " descending");
  return {
    label: label + " · Game log" + qualifier + sorted,
    games,
    grid: gameLogGrid(request, games, layout),
  };
}

// The reader may already have sorted or narrowed the selection. Preserve
// its exact order so each graphic row corresponds to its CSV/JSON record.
export function gameLogGrid(
  request: LogScope,
  games: Game[],
  layout: ReturnType<typeof logColumns>,
  players = false,
): Grid {
  const keys = layout.recordKeys ?? layout.keys;
  const matchup = layout.matchup || players;
  const opponent = matchup ? "Matchup" : "Opponent";
  return {
    columns: [
      { name: "Date", fixed: true, date: true },
      ...(players ? [{ name: "Player", identity: true, fixed: true }] : []),
      { name: opponent, identity: true, fixed: true },
      {
        name: request.period ? "Final" : "Result",
        fixed: true,
        featured: layout.field("Result").featured,
      },
      ...keys.map((k) => ({
        name: layout.field(k).title,
        ...(boxSide(k) && { sideCredit: true }),
        metric: layout.field(k).stat,
        featured: layout.field(k).featured,
      })),
    ],
    art: games.map((g) => ({
      column: opponent,
      kind: "mark",
      team: g.opponent_team_abbr,
      teamId: g.opponent_team_id,
      season: artSeason(request, g.stats?.season),
    })),
    rows: games.map((g) => [
      shortDate(g.game_date),
      ...(players ? [g.player_name ?? "—"] : []),
      (matchup ? g.team_abbr + " " : "") +
        (g.venue === "away" ? "@ " : "vs ") +
        g.opponent_team_abbr +
        (g.venue === "neutral" ? "\nNeutral" : ""),
      g.wl + " " + finalScore(g),
      ...keys.map((k) => layout.cell(g, k)),
    ]),
  };
}

function gameData(item: SampleRow, games: Game[]) {
  const data: GameResult = {
    ...item.result,
    counterpart: undefined,
    differences: undefined,
    comparison: undefined,
    drill: item.drill,
    rows: [
      {
        ...item.row,
        game_ids: games.map((g) => g.game_id),
        answer_value:
          typeof item.row.value === "number" ? item.row.value : null,
        value: games,
      },
    ],
    offset: 0,
    has_more: false,
  };

  return data;
}

export function shareableLog({ file }: Pick<PlotSource, "file">) {
  if (file.type === "game") return true;
  const { result, stage, frequency } = file.item;
  return (
    (result.request.stages.length === 1 ||
      (openedSource(result)?.name === stage.name &&
        !file.item.link &&
        !file.item.projection)) &&
    !file.item.verified &&
    !frequency &&
    (!stage.opposed || !!file.item.opposed) &&
    !stage.boundary &&
    !stage.member
  );
}

// Never export a partial log as the full sample. Preserve the original
// support records in data files even when a visual cell uses a box ratio.
export function seriesFile(series: PlotSource, filtered: boolean) {
  const { file, games: full, view = defaultLog } = series;
  if (!full) return;
  if (file.type === "game")
    return logSource(file.item, full, view, filtered, file.columns);
  const { item, records } = file;
  if (
    !records ||
    !shareableLog(series) ||
    item.total !== records.length ||
    full.length !== records.length ||
    records.some(
      ({ stage, game, links, action, rating }, i) =>
        stage !== item.stage.name ||
        links?.length ||
        action ||
        rating ||
        game.game_id !== full[i].game_id ||
        game.game_date !== full[i].game_date ||
        (item.subject === "player" ? game.player_id : game.team_id) !== item.id,
    )
  )
    return;
  const layout = logColumns(
    undefined,
    full,
    item.fields[0],
    item.fields,
    view.sort,
    false,
    item.stage,
  );
  const { games, ...table } = logGrid(
    item.stage,
    item.label,
    full,
    layout,
    view,
    filtered,
  );
  const entries = new Map(full.map((g, i) => [g, records[i]]));
  const data: StudyResult = {
    ...item.result,
    rows: [item.row],
    leaders: undefined,
    offset: 0,
    has_more: false,
    drill: item.drill ?? item.row.drill_index ?? 0,
    support: {
      count: item.total,
      records: games.map((g) => entries.get(g)!),
      links: [],
      linked_groups: 0,
      scope: null,
    },
  };
  return { ...table, data };
}
