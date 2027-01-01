import { studyInputs, appearanceView } from "../explore/studyGames";
import type { Game } from "../../api/search";
import { gameCell, gameLabel, finalScore } from "../explore/logs";
import type { Action, Support, GameStage } from "../../api/study";
import { gameStat, basketballNumber } from "../../lib/resultDisplay";
import { readable } from "../../lib/studies";
import styles from "./Study.module.css";

function clock(seconds: number) {
  const ticks = Math.round(seconds * 100);
  return (
    Math.floor(ticks / 6000) +
    ":" +
    ((ticks % 6000) / 100).toFixed(2).padStart(5, "0").replace(/\.00$/, "")
  );
}
function EventLine({ action: a, game: g }: { action: Action; game: Game }) {
  const period = a.period <= 4 ? "Q" + a.period : "OT" + (a.period - 4);
  const outcome = a.fgm || a.ftm ? "made" : a.fga || a.fta ? "missed" : "";
  return (
    <>
      <strong>
        {period} · {clock(a.clock_seconds_remaining)} left ·{" "}
        {a.area ?? a.action_type} {outcome}
      </strong>
      <div>
        {g.player_name ??
          a.player_name ??
          (a.player_id ? "Player " + a.player_id : g.team_abbr)}
        {a.passer_id ? " · Assisted by " + (a.passer_name ?? a.passer_id) : ""}{" "}
        · {a.pts} PTS
      </div>
      <small>
        Before play · Home {a.before_score_home}–{a.before_score_away} away
        <br />
        After play · Home {a.score_home}–{a.score_away} away · Action #
        {a.action_number} · Order {a.source_order_number}
      </small>
    </>
  );
}
function BoxLine({ game: g, keys }: { game: Game; keys?: string[] }) {
  const stats = g.stats;
  return (
    <>
      {stats?.period && (
        <strong>
          {stats.period} {stats.period_result} · {stats.team_pts}–
          {stats.opp_pts}
          {" · "}Final {g.wl} · {stats.final_team_pts}–{stats.final_opp_pts}
          {Number(stats.overtimes) > 0 && " · " + stats.overtimes + " OT"}
        </strong>
      )}
      {keys?.length ? (
        <div>
          {keys.map((k) => gameCell(g, k) + " " + gameLabel(k)).join(" · ")}
        </div>
      ) : (
        <div>
          {g.pts ?? "—"} PTS · {gameStat("reb", g.reb, stats)} REB ·{" "}
          {g.ast ?? "—"} AST
          {stats?.period && (
            <>
              {" "}
              · {gameStat("fgm", stats.fgm, stats)}/
              {gameStat("fga", stats.fga, stats)} FG
            </>
          )}
        </div>
      )}
      {stats?.period && g.player_id != null && (
        <small>
          {stats.role ? stats.role + " · " : ""}
          {typeof stats.minutes === "number"
            ? clock(stats.minutes * 60) + " played"
            : "Time unverified"}
          {" · "}
          {stats.game_pts ?? "—"} full-game points
        </small>
      )}
      {stats?.period &&
        Object.entries(stats).some(
          ([k, v]) =>
            v === null &&
            [
              "plus_minus",
              "pts",
              "fgm",
              "fga",
              "fg3m",
              "fg3a",
              "ftm",
              "fta",
              "reb",
              "dreb",
              "oreb",
              "ast",
              "blk",
              "stl",
              "pf",
              "tov",
            ].includes(k),
        ) && (
          <small className={styles.warn}>
            Some period credits are unverified. Missing values are shown as —.
          </small>
        )}
    </>
  );
}
function fields(
  values: Record<string, string | number | null | boolean | undefined>,
) {
  return (
    <dl className={styles.facts}>
      {Object.entries(values).map(([key, v]) => {
        const raw = key.replace(/^sample_/, "");
        const label = key.startsWith("test_")
          ? readable(key.slice(5))
          : key.startsWith("sample_")
            ? "Game sample · " + readable(raw)
            : readable(key);
        let value: string | number =
          v == null ? "—" : typeof v === "boolean" ? Number(v) : v;
        if (typeof v === "number") {
          if (
            (raw === "test_matched" || raw === "test_eligible") &&
            [0, 1].includes(v)
          )
            value = v ? "Yes" : "No";
          else if (raw === "minutes") value = clock(v * 60);
          else if (raw === "clock_seconds_remaining") value = clock(v);
          else if (
            [
              "fg_pct",
              "fg3_pct",
              "ft_pct",
              "ts_pct",
              "efg_pct",
              "fta_rate",
              "pregame_pct",
              "standing_pct",
              "win_pct",
            ].includes(raw)
          )
            value = basketballNumber(v, true);
          else if (!Number.isInteger(v)) value = Number(v.toFixed(4));
        }
        return (
          <div key={key}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        );
      })}
    </dl>
  );
}
export default function SourceRecord({
  record,
  game: g,
  compact = false,
  fields: preferred,
  stage,
}: {
  record: Support;
  game: Game;
  compact?: boolean;
  fields?: string[];
  stage?: GameStage;
}) {
  const { action, context } = record;
  const keys = stage && !action ? preferred : undefined;
  const display = keys
    ? appearanceView([{ ...record, game: g }], keys)![0].game
    : g;
  const primary =
    keys ??
    (stage && !compact && !action && !g.stats?.period
      ? studyInputs(stage).slice(0, 6)
      : []);
  const defaults = primary.length ? primary : ["pts", "reb", "ast"];
  const conditions = new Set<string>(
    [...(stage?.steps ?? []), ...(stage?.window?.after ?? [])].flatMap((t) =>
      "stat" in t &&
      (!t.owner || t.owner === "subject") &&
      !defaults.includes(t.stat)
        ? [t.stat]
        : [],
    ),
  );
  const more =
    !compact &&
    !action &&
    stage?.window &&
    context &&
    Object.keys(context).every((k) => k === "ordinal" || k === "gap");
  return (
    <>
      {!compact && (
        <div>
          {g.team_abbr} vs {g.opponent_team_abbr} · {g.venue}
          {!g.stats?.period &&
            " · Final " +
              g.wl +
              (g.stats?.team_pts != null && g.stats.opp_pts != null
                ? " " + finalScore(g)
                : "")}
        </div>
      )}
      {action ? (
        <EventLine action={action} game={g} />
      ) : primary.length && !g.stats?.period ? (
        <div>
          {primary
            .map((k) => gameCell(display, k) + " " + gameLabel(k))
            .join(" · ")}
        </div>
      ) : (
        <BoxLine game={display} keys={keys} />
      )}
      {!action && conditions.size > 0 && (
        <div>
          {[...conditions]
            .map((k) => gameCell(g, k) + " " + gameLabel(k))
            .join(" · ")}
        </div>
      )}
      {!more && context && Object.keys(context).length > 0 && (
        <div>{fields(context)}</div>
      )}
      {!compact && (
        <details>
          <summary>
            {action ? "Action credits and IDs" : "More game details"}
          </summary>
          {more && fields(context)}
          {fields({
            ...g.stats,
            game_id: g.game_id,
            team_id: g.team_id,
            opponent_id: g.opponent_team_id,
            player_id: g.player_id,
            ...action,
          })}
        </details>
      )}
    </>
  );
}
