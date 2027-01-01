import type { inspectionColumns } from "../../explore/logColumns";
import { gameCell, gameLabel } from "../../explore/logs";
import { shortDate } from "../../explore/gameScope";
import usePresentation from "../../../hooks/usePresentation";
import { focusGame } from "../../../lib/gameFocus";
import { BoxLink } from "../../explore/Games";
import Art from "../../explore/Art";
import { artSeason } from "../../../lib/artwork";
import {
  supportingKeys,
  outcomeStreak,
  supportingMetric,
  gameValue,
  pairedBox,
} from "../../../lib/gameOrder";
import { sortableColumns, type Sorting } from "./sortableColumns";
import { useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Game, GameResult } from "../../../api/search";
import { amount, gameStat } from "../../../lib/resultDisplay";
import ResultTable, { type ResultTableColumn } from "../primitives/ResultTable";
import GameDetails from "./GameDetails";
import styles from "./GameAnswer.module.css";

const headers: Record<string, string> = {
  double_double: "DD",
  triple_double: "TD",
  clutch_events: "Actions",
  plus_minus: "+/−",
  minutes: "Min",
  usg_pct: "Est. usage",
  ast_pct: "AST%",
  reb_pct: "REB%",
  tov_pct: "TOV%",
  standing_pct: "Standings %",
  pregame_pct: "Pregame %",
  fg_pct: "FG%",
  fg3_pct: "3P%",
  ft_pct: "FT%",
  efg_pct: "eFG%",
  ts_pct: "TS%",
  off_rating: "ORtg",
  def_rating: "DRtg",
  net_rating: "NetRtg",
  possessions: "Poss",
  opp_possessions: "Opp poss",
  opp_pts: "Opp pts",
  elapsed: "Min",
  clock_ranges: "Elapsed intervals (min:sec)",
};

export default function SupportingGames({
  result,
  games,
  compact,
  layout,
  sorting,
  highlight,
  scrollOwner,
  full,
  page,
}: {
  result: GameResult;
  games: Game[];
  compact?: boolean;
  layout?: ReturnType<typeof inspectionColumns>;
  sorting?: Sorting;
  highlight?: number;
  scrollOwner?: object;
  full?: Game[];
  page?: (offset: number) => void;
}) {
  const [open, setOpen] = useState<Game | null>(null);
  const [target, focus] = useState<Game>();
  const root = useRef<HTMLDivElement>(null);
  const pending = useRef(false);
  useLayoutEffect(() => {
    if (!pending.current || !target) return;
    const i = (full ?? games).indexOf(target);
    if (i < 0) return;
    const button = root.current?.querySelector<HTMLButtonElement>(
      '[data-box-entry="' + i + '"]',
    );
    if (!button) return;
    pending.current = false;
    focusGame(button);
  }, [target, games, full]);
  function returnTo(index: number) {
    pending.current = true;
    focus((full ?? games)[index]);
    if (full) page?.(Math.floor(index / result.page_size) * result.page_size);
  }
  const detailId = useId();
  const pair = pairedBox(result);
  const boxGame = useMemo(
    () => (pair ? games.slice(0, 1) : undefined),
    [pair, games],
  );
  const metric = supportingMetric(result);
  const [more, setMore] = usePresentation(
    scrollOwner ?? result,
    "supportStats",
    false,
  );
  const outcome =
    layout?.field("Result").featured ??
    (result.request.calculation === "record" || outcomeStreak(result));
  const record = compact && outcome;
  const lead = outcome ? "wl" : (layout?.keys[0] ?? metric);
  const available = [
    ...new Set([...(layout?.keys ?? []), ...supportingKeys(result, games)]),
  ];
  const extra =
    compact &&
    result.request.calculation !== "rate" &&
    available.some((k) => k !== lead && !layout?.recordKeys?.includes(k));
  const keys = available.filter(
    (k) =>
      !extra ||
      more ||
      k === lead ||
      layout?.recordKeys?.includes(k) ||
      sorting?.sort?.column === k,
  );
  const showOpponent =
    compact &&
    result.rows[0].team_abbrs?.length === 1 &&
    games.every((g) => g.team_abbr === result.rows[0].team_abbrs?.[0]);
  const showSeconds =
    keys.includes("minutes") &&
    games.some((game) => typeof game.stats?.appearance_seconds === "number");
  const mixed = result.request.subject !== "team" && !result.rows[0]?.player_id;
  const columns: ResultTableColumn<Game>[] = [
    {
      key: pair ? "team" : "date",
      rowHeader: !!sorting,
      headerClassName: sorting ? styles.identity : undefined,
      cellClassName: sorting ? styles.identity : undefined,
      header: pair ? "Team" : "Date",
      minWidth: compact ? "0" : "5rem",
      render: (game) => (
        <div className={compact ? styles.dateBox : undefined}>
          <button
            type="button"
            className={styles.player}
            aria-expanded={open === game}
            aria-controls={open === game ? detailId : undefined}
            aria-label={`Game details for ${game.player_name || game.team_abbr} on ${game.game_date}, ${game.game_id}`}
            onClick={() => setOpen(open === game ? null : game)}
          >
            {pair ? (
              <>
                <Art
                  compact
                  team={game.team_abbr}
                  teamId={game.team_id}
                  season={artSeason(result.request, game.stats?.season)}
                />{" "}
                {game.team_abbr}
                <small className={styles.detail}>{game.venue}</small>
              </>
            ) : (
              <time dateTime={game.game_date}>
                {shortDate(game.game_date).replace(/, \d{4}$/, "")}{" "}
                <small className={styles.detail}>
                  {game.game_date.slice(0, 4)}
                </small>
              </time>
            )}
            {mixed && (
              <small className={styles.detail}>{game.player_name}</small>
            )}
          </button>
          {!pair && (
            <BoxLink
              compact={compact}
              result={result}
              games={full ?? games}
              game={game}
              onReturn={returnTo}
              pageOnly={
                !full &&
                (result.has_more ||
                  result.offset > 0 ||
                  games.length < result.rows[0].sample.performances)
              }
            />
          )}
        </div>
      ),
    },
    {
      key: "matchup",
      header: showOpponent ? "Opp" : "Game",
      minWidth: showOpponent ? "3rem" : "5rem",
      render: (game) => (
        <>
          <span style={{ whiteSpace: "nowrap" }}>
            {!showOpponent && game.team_abbr + " "}
            {game.venue === "away" ? "@" : "vs"}{" "}
            {record && showOpponent && (
              <>
                <Art
                  compact
                  team={game.opponent_team_abbr}
                  teamId={game.opponent_team_id}
                  season={artSeason(result.request, game.stats?.season)}
                />{" "}
              </>
            )}
            {game.opponent_team_abbr}
          </span>
          <small className={styles.detail}>
            {[
              game.venue === "neutral" && "Neutral",
              game.stats?.role,
              game.stats?.round,
              game.stats?.network,
            ]
              .filter(Boolean)
              .join(" · ")}
          </small>
        </>
      ),
    },
    {
      key: "wl",
      header: result.request.period ? "Final" : "W/L",
      minWidth: "0",
      render: (game) => (
        <>
          <strong className={game.wl === "W" ? styles.win : styles.loss}>
            {game.wl}
          </strong>
          {result.request.period &&
            game.stats?.final_team_pts != null &&
            game.stats.final_opp_pts != null &&
            " " + game.stats.final_team_pts + "–" + game.stats.final_opp_pts}
          {!pair &&
            game.stats?.team_pts != null &&
            game.stats.opp_pts != null && (
              <small className={styles.detail}>
                {result.request.period && result.request.period + " "}
                {game.stats.team_pts}–{game.stats.opp_pts}
              </small>
            )}
        </>
      ),
    },
    ...keys.map((key) => ({
      key,
      header:
        key === "minutes" && showSeconds ? (
          "Time"
        ) : layout?.keys.includes(key) ? (
          key.startsWith("player:") ? (
            <span>{layout.field(key).title}</span>
          ) : (
            layout.field(key).title
          )
        ) : (
          (headers[key] ?? gameLabel(key))
        ),
      minWidth: key === "clock_ranges" ? "12rem" : "0",
      numeric: key !== "clock_ranges",
      nowrap: key === "clock_ranges" ? false : undefined,
      render: (game: Game) => {
        const stat = gameValue(game, key);
        if (key === "minutes" && showSeconds) {
          const seconds = game.stats?.appearance_seconds;
          if (typeof seconds === "number") return amount(seconds) + "s";
          if (typeof stat === "number") return amount(stat) + "m";
        }
        // A disputed input must remain visible beside an unavailable rate.
        if (
          key === metric &&
          stat == null &&
          result.request.period &&
          game.stats
        ) {
          const s = game.stats;
          const affected = keys.find(
            (k) =>
              k !== key &&
              s[k] == null &&
              s[k + "_min"] != null &&
              s[k + "_max"] != null,
          );
          if (affected)
            return (
              <>
                Uncertain
                <small className={styles.detail}>
                  {gameStat(affected, null, s)} {gameLabel(affected)}
                </small>
              </>
            );
        }
        if (layout?.keys.includes(key)) return layout.cell(game, key);
        return gameCell(game, key);
      },
    })),
  ];
  return (
    <div ref={root}>
      {boxGame?.length ? (
        <div className={styles.hint + " spread"}>
          Select a team for details.{" "}
          <BoxLink result={result} games={boxGame} game={boxGame[0]} />
        </div>
      ) : (
        <p
          className={
            extra ? styles.hint + " " + styles.statOptions : styles.hint
          }
        >
          Select a date for game details.
          {extra && (
            <button
              type="button"
              aria-expanded={more}
              onClick={() => setMore(!more)}
            >
              {more ? "Fewer stats" : "More stats"}
            </button>
          )}
          {showSeconds && " Times show reported seconds (s) or minutes (m)."}
        </p>
      )}
      <ResultTable
        columns={sortableColumns(
          pair ? columns.filter((c) => c.key !== "matchup") : columns,
          sorting,
        )}
        scrollOwner={scrollOwner}
        highlightRow={highlight ?? (target ? games.indexOf(target) : undefined)}
        rows={games}
        className={
          compact ? styles.table + " " + styles.selectedGames : styles.table
        }
        ariaLabel={
          result.request.period && result.request.period !== "OT"
            ? "Supporting periods"
            : pair
              ? "Team scores"
              : "Supporting games"
        }
        rowDetail={
          open
            ? {
                row: open,
                content: (
                  <GameDetails
                    id={detailId}
                    game={open}
                    featured={metric}
                    request={result.request}
                  />
                ),
              }
            : undefined
        }
        highlightColumnKey={lead}
        getRowKey={(row) => [row.game_id, row.team_id, row.player_id].join("-")}
      />
    </div>
  );
}
