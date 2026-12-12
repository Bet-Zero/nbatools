import { useId, useState } from "react";
import type { Game, GameResult } from "../../../api/search";
import { amount, percentage } from "../../../lib/resultDisplay";
import ResultTable, { type ResultTableColumn } from "../primitives/ResultTable";
import GameDetails from "./GameDetails";
import styles from "./GameAnswer.module.css";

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
  const focus = Object.hasOwn(shotBasis, metric)
    ? shotBasis[metric as keyof typeof shotBasis]
    : [metric];
  const extras = games.some((g) => g.stats)
    ? focus.filter((k) => games.some((g) => k in (g.stats ?? {})))
    : [];
  const common =
    result.request.basis === "on_off"
      ? ["minutes", "plus_minus"]
      : result.request.basis === "clutch"
        ? ["pts", "clutch_events", "fga"]
        : ["pts", "reb", "ast"];
  const keys = Array.from(new Set([...extras, ...common])).slice(0, 3);
  const mixed = result.request.subject !== "team" && !result.rows[0]?.player_id;
  const columns: ResultTableColumn<Game>[] = [
    {
      key: "date",
      header: "Date · ID",
      minWidth: "0",
      render: (game) => (
        <button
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
        </button>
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
        key === "clutch_events"
          ? "Actions"
          : key === "plus_minus"
            ? "+/−"
            : key === "minutes"
              ? "Min"
              : key.toUpperCase().replaceAll("_", " "),
      minWidth: "0",
      numeric: true,
      render: (game: Game) => {
        const stat =
          game.stats?.[key] ??
          (key === "pts" || key === "reb" || key === "ast" ? game[key] : null);
        if (typeof stat === "string") return stat;
        return key === "standing_pct" || key === "pregame_pct"
          ? percentage("win_pct", stat)
          : amount(stat);
      },
    })),
  ];
  return (
    <>
      <p className={styles.hint}>Select a date for game details.</p>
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
