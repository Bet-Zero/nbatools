import {
  metricLabels,
  periods,
  sources,
  type Game,
  type GameRequest,
  type Metric,
  type Step,
} from "../../../api/search";
import { amount, percentage } from "../../../lib/resultDisplay";
import { metricLabel, rates } from "../../../lib/search";
import styles from "./GameAnswer.module.css";

type Stats = NonNullable<Game["stats"]>;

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
  if (key === "presence_state") return "On/off court";
  return key.charAt(0).toUpperCase() + key.slice(1).replaceAll("_", " ");
}

function displayStat(key: string, value: Stats[string]) {
  if (typeof value === "string") return value;
  const metric = key.replace(/^(opp|team)_/, "") as Metric;
  if (
    rates.has(metric) ||
    metric === "standing_pct" ||
    metric === "pregame_pct"
  )
    return percentage(metric, value);
  if (metric === "minutes" && value && value > 0 && value < 1)
    return amount(value) + " (" + amount(value * 60) + " sec)";
  return amount(value);
}

function facts(stats: Stats, keys: string[], period?: GameRequest["period"]) {
  return (
    <dl className={styles.facts}>
      {keys.map((key) => (
        <div key={key}>
          <dt>{label(key, period)}</dt>
          <dd>{displayStat(key, stats[key])}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function GameDetails({
  id,
  game,
  request,
}: {
  id: string;
  game: Game;
  request: GameRequest;
}) {
  const { period, metric, basis = "game", steps } = request;
  const stats: Stats = {
    pts: game.pts,
    reb: game.reb,
    ast: game.ast,
    ...game.stats,
  };
  const main = [
    ...new Set([
      metric,
      ...steps.flatMap(requestedStats),
      "minutes",
      "pts",
      "reb",
      "ast",
      "plus_minus",
      "clutch_events",
      "presence_state",
    ]),
  ].filter((key) => stats[key] != null);
  const other = Object.keys(stats)
    .filter((key) => stats[key] != null && !main.includes(key))
    .sort();
  return (
    <section id={id} aria-label="Game details" className={styles.gameDetails}>
      <h3>
        {game.player_name && game.player_name + " · "}
        {game.team_abbr} vs {game.opponent_team_abbr} ·{" "}
        {period ? periods[period] : sources[basis]}
      </h3>
      {facts(stats, main, period)}
      {other.length > 0 && (
        <details>
          <summary>Other recorded stats</summary>
          {facts(stats, other, period)}
        </details>
      )}
    </section>
  );
}
