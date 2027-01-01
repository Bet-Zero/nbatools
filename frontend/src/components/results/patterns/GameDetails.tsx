import {
  metricLabels,
  periods,
  sources,
  type BoxStats,
  type Game,
  type GameRequest,
  type Metric,
  type Participant,
  type Step,
} from "../../../api/search";
import { amount, gameStat } from "../../../lib/resultDisplay";
import { metricLabel } from "../../../lib/search";
import styles from "./GameAnswer.module.css";

function requestedStats(step: Step): string[] {
  if ("op" in step) return step.conditions.flatMap(requestedStats);
  if ("field" in step) {
    const name = step.field === "situation" ? step.value : step.field;
    return [step.side === "opponent" ? "opp_" + name : name];
  }
  if (!("stat" in step)) return [];
  const owner =
    step.owner === "team" ? "team_" : step.owner === "opponent" ? "opp_" : "";
  return [owner + step.stat];
}

function label(key: string, period?: GameRequest["period"]): string {
  if (Object.hasOwn(metricLabels, key))
    return metricLabel(key as Metric, period);
  if (key.startsWith("team_"))
    return "Team " + label(key.slice(5), period).toLowerCase();
  if (key.startsWith("opp_"))
    return "Opponent " + label(key.slice(4), period).toLowerCase();
  if (key === "elapsed") return "Elapsed minutes";
  if (key === "clock_ranges") return "Elapsed intervals (min:sec)";
  if (key === "presence_state") return "On/off court";
  if (key === "appearance_seconds") return "Time played";
  return key.charAt(0).toUpperCase() + key.slice(1).replaceAll("_", " ");
}

function facts(
  stats: BoxStats,
  keys: string[],
  period?: GameRequest["period"],
) {
  const seconds = stats.appearance_seconds;
  const visible = keys.filter((key) => key !== "minutes" || seconds == null);
  if (!visible.length) return null;
  return (
    <dl className={styles.facts}>
      {visible.map((key) => (
        <div key={key}>
          <dt>{label(key, period)}</dt>
          <dd>
            {key === "appearance_seconds" && typeof seconds === "number"
              ? amount(seconds) + "s reported"
              : gameStat(key, stats[key], stats)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function NamedPlayer({ player, game }: { player: Participant; game: Game }) {
  const { participation, appearance_team_abbr, stats } = player;
  const team =
    player.side === "team" ? game.team_abbr : game.opponent_team_abbr;
  const keys = [
    ...new Set(["pts", "reb", "ast", "minutes", ...Object.keys(stats)]),
  ].filter((key) => Object.hasOwn(stats, key));
  return (
    <div className={styles.participant}>
      <h4>{player.player_name?.trim() || "Player name unavailable"}</h4>
      <p>
        {player.side === "opponent" && "Opponent · "}
        {participation === "played"
          ? "Played for "
          : participation === "did_not_play"
            ? "Did not play for "
            : "Participation unknown for "}
        {team}
        {appearance_team_abbr &&
          appearance_team_abbr !== team &&
          " · Played for " + appearance_team_abbr}
      </p>
      {participation === "played" && facts(stats, keys)}
    </div>
  );
}

export default function GameDetails({
  id,
  game,
  request,
  featured = request.metric,
}: {
  id?: string;
  game: Game;
  request: GameRequest;
  featured?: Metric;
}) {
  const { period, basis = "game", steps } = request;
  const stats: BoxStats = {
    pts: game.pts,
    reb: game.reb,
    ast: game.ast,
    ...game.stats,
  };
  const team = request.subject === "team";
  if (team) delete stats.plus_minus;
  const main = [
    ...new Set([
      featured,
      ...steps.flatMap(requestedStats),
      team ? "margin" : "minutes",
      "appearance_seconds",
      "pts",
      "reb",
      "ast",
      "plus_minus",
      "clutch_events",
      "presence_state",
      "clock_ranges",
    ]),
  ].filter((key) => stats[key] != null);
  const other = Object.keys(stats)
    .filter((key) => stats[key] != null && !main.includes(key))
    .sort();
  const selected = (
    <>
      {facts(stats, main, period)}
      {game.participants?.map((player) => (
        <NamedPlayer
          key={player.side + player.player_id}
          game={game}
          player={player}
        />
      ))}
    </>
  );
  if (!id) return <div className={styles.gameDetails}>{selected}</div>;
  return (
    <section id={id} aria-label="Game details" className={styles.gameDetails}>
      <h3>
        {game.player_name && game.player_name + " · "}
        {game.team_abbr} vs {game.opponent_team_abbr} ·{" "}
        {period ? periods[period] : sources[basis]}
      </h3>
      <small>Game ID {game.game_id}</small>
      {selected}
      {other.length > 0 && (
        <details>
          <summary>Other recorded stats</summary>
          {facts(stats, other, period)}
        </details>
      )}
    </section>
  );
}
