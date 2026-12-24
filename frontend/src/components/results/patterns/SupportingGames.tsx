import {BoxLink} from "../../explore/Games"
import catalog from "../../../api/statLines.json";
import { useId, useState } from "react";
import type { Game, GameResult } from "../../../api/search";
import { amount, gameStat } from "../../../lib/resultDisplay";
import ResultTable, { type ResultTableColumn } from "../primitives/ResultTable";
import GameDetails from "./GameDetails";
import styles from "./GameAnswer.module.css";

const headers: Record<string, string> = {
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
};

export default function SupportingGames({
  result,
  games,
}: {
  result: GameResult;
  games: Game[];
}) {
  const [open, setOpen] = useState<Game | null>(null);
  const detailId = useId();
  const metric = result.request.metric;
  const shotBasis = {
    fg_pct: ["fgm", "fga"],
    fg3_pct: ["fg3m", "fg3a"],
    ft_pct: ["ftm", "fta"],
    efg_pct: ["fgm", "fga", "fg3m"],
    ts_pct: ["pts", "fga", "fta"],
    off_rating: ["pts", "possessions"],
    def_rating: ["opp_pts", "opp_possessions"],
    pace: ["possessions", "opp_possessions", "elapsed"],
    net_rating: ["pts", "opp_pts", "possessions"],
  };
  const inputs = Object.hasOwn(shotBasis, metric)
    ? shotBasis[metric as keyof typeof shotBasis]
    : [];
  const extras = [metric, ...inputs].filter((key) =>
    games.some((game) => key in (game.stats ?? {})),
  );
  const common =
    result.request.basis === "on_off"
      ? ["minutes", "plus_minus"]
      : result.request.basis === "clutch"
        ? ["pts", "clutch_events", "fga"]
        : ["pts", "reb", "ast"];
  const keys = result.request.analysis
    ? Array.from(
        new Set([
          // The outcome already has its own column.
          ...result.request.analysis.measures
            .flatMap((k) => catalog[k].inputs)
            .filter((key) => key !== "wl"),
          ...result.request.analysis.minimums.flatMap((m) =>
            m.stat === "games" ? [] : [m.stat],
          ),
        ]),
      )
    : Array.from(new Set([...extras, ...common])).slice(0, 3);
  const showSeconds =
    keys.includes("minutes") &&
    games.some((game) => typeof game.stats?.appearance_seconds === "number");
  const mixed = result.request.subject !== "team" && !result.rows[0]?.player_id;
  const columns: ResultTableColumn<Game>[] = [
    {
      key: "date",
      header: "Date · ID",
      minWidth: "0",
      render: (game) => (
        <><button
          type="button"
          className={styles.player}
          aria-expanded={open === game}
          aria-controls={open === game ? detailId : undefined}
          aria-label={`Game details for ${game.player_name || game.team_abbr} on ${game.game_date}, ${game.game_id}`}
          onClick={() => setOpen(open === game ? null : game)}
        >
          <time dateTime={game.game_date}>{game.game_date}</time>
          <small className={styles.detail}>{game.game_id}</small>
          {mixed && <small className={styles.detail}>{game.player_name}</small>}
        </button><BoxLink result={result} games={games} game={game}/></>
      ),
    },
    {
      key: "matchup",
      header: "Game",
      nowrap: false,
      minWidth: "0",
      render: (game) => (
        <>
          {game.team_abbr} {game.venue === "away" ? "@" : "vs"}{" "}
          {game.opponent_team_abbr}
          <small className={styles.detail}>
            {[
              game.venue,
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
          {game.stats?.team_pts != null && game.stats.opp_pts != null && (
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
        key === "minutes" && showSeconds
          ? "Time"
          : (headers[key] ?? key.toUpperCase().replaceAll("_", " ")),
      minWidth: "0",
      numeric: true,
      render: (game: Game) => {
        const stat =
          game.stats?.[key] ??
          (key === "pts" || key === "reb" || key === "ast" ? game[key] : null);
        if (key === "minutes" && showSeconds) {
          const seconds = game.stats?.appearance_seconds;
          if (typeof seconds === "number") return amount(seconds) + "s";
          if (typeof stat === "number") return amount(stat) + "m";
        }
        return gameStat(key, stat, game.stats);
      },
    })),
  ];
  return (
    <>
      <p className={styles.hint}>
        Select a date for game details.
        {showSeconds && " Times show reported seconds (s) or minutes (m)."}
      </p>
      <ResultTable
        columns={columns}
        rows={games}
        className={styles.table}
        ariaLabel={
          result.request.period && result.request.period !== "OT"
            ? "Supporting periods"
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
                    request={result.request}
                  />
                ),
              }
            : undefined
        }
        highlightColumnKey={metric}
        getRowKey={(row) => [row.game_id, row.team_id, row.player_id].join("-")}
      />
    </>
  );
}
