import { useContext, useLayoutEffect, useRef, type CSSProperties } from "react";
import type { GameBox } from "../../api/client";
import type { Game, GameResult, GameRequest, Step } from "../../api/search";
import type { Support, PeriodScope } from "../../api/study";
import { Settings } from "../../hooks/preferences";
import { describeScope, seasonSpan } from "../../lib/search";
import GameDetails from "../results/patterns/GameDetails";
import SourceRecord from "../study/SourceRecord";
import Art from "./Art";
import { artSeason } from "../../lib/artwork";
import { gameCell, gameLabel, gameValue, logMetric } from "./logs";
import { pairedBox, combinedClubs } from "../../lib/gameOrder";
import { conditionProof } from "./playerCredits";
import { sideCredits } from "./logColumns";

export type GameOrigin =
  | GameResult
  | {
      generation: string;
      request: Pick<GameRequest, "season" | "season_type" | "end_season"> & {
        period?: PeriodScope | null;
        measures?: string[];
        by?: string[];
        basis?: string;
        subject?: string;
        steps?: Step[];
        window?: { after?: Step[] };
      };
      caption: string;
      records: Support[];
      evidenceFields?: string[];
      matching?: Set<Game>;
    };

function gameMeasure(result: GameOrigin) {
  if ("caption" in result) return result.evidenceFields?.[0];
  if (result.request.matchup || result.request.basis === "on_off") return;
  return logMetric(result);
}

function featured(game: Game, metric?: string) {
  if (metric === "double_double" || metric === "triple_double")
    return (
      <>
        {gameLabel(metric)} · {gameCell(game, metric)}
      </>
    );
  return metric && gameValue(game, metric) != null ? (
    <>
      {gameCell(game, metric)}
      {"\u00a0"}
      {gameLabel(metric)}
    </>
  ) : null;
}

/** Navigation over the same ordered sample as the opener. Bound the
 * rendered list even for a study with thousands of observations. */
export function GameList({
  games,
  index,
  result,
  choose,
  disabled,
}: {
  games: Game[];
  index: number;
  result: GameOrigin;
  choose: (n: number) => void;
  disabled?: boolean;
}) {
  const current = useRef<HTMLButtonElement>(null);
  const key = gameMeasure(result);
  const selectedGame = games[index];
  const first = Math.max(0, Math.min(games.length - 50, index - 24));
  const last = Math.min(games.length, first + 50);
  useLayoutEffect(() => {
    const item = current.current;
    const list = item?.parentElement;
    if (
      item &&
      list &&
      (item.offsetTop < list.scrollTop ||
        item.offsetTop + item.offsetHeight > list.scrollTop + list.clientHeight)
    )
      list.scrollTop =
        item.offsetTop - list.clientHeight / 2 + item.offsetHeight / 2;
  }, [index]);
  return (
    <aside className="boxList" aria-label="Supporting games in current order">
      {selectedGame.player_name && (
        <div className="boxSubject">
          <Art
            team={selectedGame.team_abbr}
            teamId={selectedGame.team_id}
            season={artSeason(result.request, selectedGame.stats?.season)}
          />
          <b>{selectedGame.player_name}</b>
          <small>
            {"caption" in result
              ? selectedGame.game_date
              : seasonSpan(result.request)}{" "}
            · {result.request.season_type}
          </small>
        </div>
      )}
      <div className="spread">
        <b>Supporting games</b>
        <small>
          {games.length > 50 ? first + 1 + "–" + last + " of " : ""}
          {games.length} {games.length === 1 ? "game" : "games"}
        </small>
      </div>
      <div
        className="boxChoices"
        role="toolbar"
        aria-label="Choose a game"
        aria-orientation="vertical"
        onKeyDown={(e) => {
          const item = e.target as HTMLButtonElement;
          const next =
            e.key === "ArrowUp"
              ? item.previousElementSibling
              : e.key === "ArrowDown"
                ? item.nextElementSibling
                : e.key === "Home"
                  ? e.currentTarget.firstElementChild
                  : e.key === "End"
                    ? e.currentTarget.lastElementChild
                    : null;
          if (next instanceof HTMLButtonElement) {
            e.preventDefault();
            next.focus();
          }
        }}
      >
        {games.slice(first, last).map((g, i) => {
          const at = i + first;
          const selected = at === index;
          return (
            <button
              key={at}
              type="button"
              ref={selected ? current : undefined}
              aria-current={selected}
              tabIndex={selected ? 0 : -1}
              disabled={disabled}
              onClick={() => {
                if (!selected) choose(at);
              }}
            >
              <small>{g.game_date}</small>
              <span>
                {g.team_abbr} {g.venue === "away" ? "@" : "vs"}{" "}
                {g.opponent_team_abbr}
              </span>
              <b data-result={g.wl}>{g.wl}</b>
              <strong>{featured(g, key)}</strong>
            </button>
          );
        })}
      </div>
    </aside>
  );
}

function Club({
  abbr,
  venue,
  season,
  id,
}: {
  abbr: string;
  venue: string;
  season?: string;
  id?: number;
}) {
  const { accent } = useContext(Settings);
  return (
    <span
      className="scoreClub"
      style={{ "--club": accent(abbr) } as CSSProperties}
    >
      <Art team={abbr} season={season} teamId={id} />
      <small>{venue}</small>
    </span>
  );
}

type Side = GameBox["teams"][number];
function Periods({ teams }: { teams: Side[] }) {
  const columns = Object.keys(teams[0].periods || {}).sort((a, b) =>
    a === "OT" ? 1 : b === "OT" ? -1 : a.localeCompare(b),
  );
  if (
    !columns.length ||
    !teams.every((t) => columns.every((k) => t.periods?.[k] != null))
  )
    return <small>Quarter scores unavailable</small>;
  return (
    <div className="periodScores">
      <table aria-label="Period scores and final total">
        <thead>
          <tr>
            <th scope="col">Team</th>
            {columns.map((k) => (
              <th key={k} scope="col">
                {k === "OT" ? "OT total" : k}
              </th>
            ))}
            <th scope="col">Final</th>
          </tr>
        </thead>
        <tbody>
          {teams.map((t) => (
            <tr key={t.id}>
              <th scope="row">{t.abbr}</th>
              {columns.map((k) => (
                <td key={k}>{t.periods![k]}</td>
              ))}
              <td>{t.stats.pts ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function GameScore({
  g,
  result,
  teams,
}: {
  g: Game;
  result: GameOrigin;
  teams: Side[];
}) {
  // A game can have multiple actors and actions. Match the selected object.
  const evidence =
    "records" in result
      ? result.records.find((item) => item.game === g)
      : undefined;
  const [own, other] = teams;
  // A period or event total is never a fallback final score.
  const fullGame =
    !("caption" in result) &&
    !g.stats?.period &&
    (!result.request.basis || result.request.basis === "game");
  const ownPts =
    own?.stats.pts ??
    g.stats?.final_team_pts ??
    (fullGame ? g.stats?.team_pts : null) ??
    "…";
  const otherPts =
    other?.stats.pts ??
    g.stats?.final_opp_pts ??
    (fullGame ? g.stats?.opp_pts : null) ??
    "…";
  const paired = !("caption" in result) && pairedBox(result) && result;
  const sides = sideCredits(g, result.request, teams);
  const players = conditionProof(
    g,
    result.request,
    teams,
    "caption" in result ? undefined : result,
  );
  const metric = gameMeasure(result);
  const record =
    "caption" in result
      ? result.request.measures?.every((m) =>
          ["wins", "losses", "win_pct"].includes(m),
        )
      : result.request.calculation === "record";
  const value =
    sides.some((s) => s.key === metric) || (sides.length && record)
      ? null
      : featured(g, metric);
  const next = "caption" in result && result.evidenceFields?.[1];
  const secondary =
    next && !sides.some((s) => s.key === next) && featured(g, next);
  const checked = "caption" in result ? result.matching : undefined;
  const season = artSeason(result.request, g.stats?.season);
  return (
    <>
      <div className="scoreHeader">
        <small>
          <time dateTime={g.game_date}>
            {new Date(g.game_date + "T12:00").toLocaleDateString("en-US", {
              month: "short",
              day: "numeric",
              year: "numeric",
            })}
          </time>{" "}
          ·{" "}
          {result.request.season_type === "Regular Season"
            ? "Regular season"
            : result.request.season_type}
        </small>
        <h2 aria-live="polite">
          <Club
            abbr={g.team_abbr}
            id={g.team_id}
            season={season}
            venue={g.venue}
          />
          <span className="scoreLine">
            <small>Final</small>
            <strong>
              {ownPts} <span>–</span> {otherPts}
            </strong>
          </span>
          <Club
            abbr={g.opponent_team_abbr}
            id={g.opponent_team_id}
            season={season}
            venue={other?.venue ?? ""}
          />
        </h2>
      </div>
      {!!teams.length && <Periods teams={teams} />}
      <details className="gameReason" key={g.game_id}>
        <summary>
          <span>
            <b>
              {paired ? (
                <>
                  {combinedClubs(paired.rows[0], paired)} ·{" "}
                  {paired.rows[0].answer_value} combined points
                </>
              ) : (
                <>
                  {value && g.stats?.period ? g.stats.period + " · " : ""}
                  {g.player_name ?? g.team_abbr} ·{" "}
                  {value ?? (g.wl === "W" ? "Win" : "Loss")}
                </>
              )}
              {secondary && <> · {secondary}</>}
              {sides.length > 0 && (
                <> · {sides.map((s) => s.text).join(" · ")}</>
              )}
            </b>
            {players.extra.map((text, i) => (
              <small key={i}>{text}</small>
            ))}
            {g.participants?.map((p, i) => {
              const proof = players.forPlayer(p);
              return (
                <small key={p.side + p.player_id + "-" + i}>
                  {p.player_name || p.player_id}{" "}
                  {p.participation === "played"
                    ? "played"
                    : p.participation === "unknown"
                      ? "participation disputed"
                      : "did not appear"}{" "}
                  for {p.side === "team" ? g.team_abbr : g.opponent_team_abbr}
                  {p.appearance_team_abbr && p.participation !== "played"
                    ? " · played for " + p.appearance_team_abbr
                    : ""}
                  {proof && " · " + proof}
                </small>
              );
            })}
          </span>
          <span>
            {checked
              ? checked.has(g)
                ? "Matched"
                : "No match"
              : "Why it counted"}
          </span>
        </summary>
        <div>
          {g.team_abbr} · {g.wl === "W" ? "Win" : "Loss"} · {g.venue}
          <p>
            {"caption" in result
              ? result.caption
              : describeScope(result.request, result.identities)}
          </p>
          {g.stats?.period
            ? [g.stats.period, g.stats.period_result].filter(Boolean).join(" ")
            : ""}
          {Object.entries(g.stats || {})
            .filter(
              ([key]) => key.startsWith("diff_") || key === "matched_test",
            )
            .map(([k, v]) => (
              <div key={k}>
                {k === "matched_test"
                  ? v == null
                    ? "Unverified"
                    : v
                      ? "Hit"
                      : "Miss"
                  : "Δ " + gameLabel(k.slice(5)) + " " + (v ?? "Unknown")}
              </div>
            ))}
          {"caption" in result
            ? evidence && (
                <div>
                  <SourceRecord record={evidence} game={g} compact />
                </div>
              )
            : !result.matchup && (
                <GameDetails game={g} request={result.request} />
              )}
          <div>
            <small>Game {g.game_id}</small>
          </div>
        </div>
      </details>
    </>
  );
}
