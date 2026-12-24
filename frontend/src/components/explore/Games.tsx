import WideTable from "./WideTable";
import BoxParticipation from "./BoxParticipation";
import { definition } from "./boardColumns";
import RetryButton from "../RetryButton";
import { ApiRequestError } from "../../api/requestError";
import usePresentation from "../../hooks/usePresentation";
import {
  useCallback,
  useLayoutEffect,
  useEffect,
  useRef,
  useState,
} from "react";
import { fetchBox, type GameBox } from "../../api/client";
import type { Game, GameResult, GameRequest } from "../../api/search";
import type { Support } from "../../api/study";
import GameDetails from "../results/patterns/GameDetails";
import SourceRecord from "../study/SourceRecord";
import { describeScope } from "../../lib/search";
import { focusGame } from "../../lib/gameFocus";

import {
  gameLabel,
  gameFields,
  gameCell,
  orderedGames,
  defaultLog,
  type LogView,
} from "./logs";
const categories = {
  Traditional: [
    "minutes",
    "pts",
    "reb",
    "ast",
    "stl",
    "blk",
    "tov",
    "plus_minus",
  ],
  Shooting: [
    "fgm",
    "fga",
    "fg_pct",
    "fg3m",
    "fg3a",
    "fg3_pct",
    "ftm",
    "fta",
    "ft_pct",
  ],
  More: ["oreb", "dreb", "pf", "plus_minus", "efg_pct", "ts_pct", "fta_rate"],
};
const listings = {
  inactive: "Inactive",
  did_not_dress: "Did not dress",
  not_with_team: "Not with team",
  did_not_play: "Did not play",
};
const boxCell = (k: string, value: number | null | undefined) =>
  value != null && (k.endsWith("_pct") || k === "fta_rate")
    ? (value * 100).toFixed(1) + "%"
    : formatted(value);
const formatted = (n: number | null | undefined) =>
  n == null
    ? "—"
    : n !== 0 && Math.abs(n) < 0.05
      ? n < 0
        ? "−<0.1"
        : "<0.1"
      : Number(n.toFixed(1));
type GameOrigin =
  | GameResult
  | {
      generation: string;
      request: Pick<GameRequest, "season" | "season_type">;
      caption: string;
      records: Support[];
    };

export function BoxLink({
  result,
  games,
  game,
  onReturn,
  pageOnly,
}: {
  result: GameOrigin;
  games: Game[];
  game: Game;
  onReturn?: (index: number) => void;
  pageOnly?: boolean;
}) {
  const [selected, open] = useState<number | null>(null);
  const at = games.indexOf(game);
  const moved = useRef<number | undefined>(undefined);
  const close = useCallback(() => {
    open(null);
    if (moved.current != null && moved.current !== at)
      onReturn?.(moved.current);
    moved.current = undefined;
  }, [onReturn, at]);
  if (at < 0 || !/^00[24]\d{7}$/.test(game.game_id)) return null;
  return (
    <span className="explore">
      <button
        type="button"
        className="boxLink"
        data-box-entry={at}
        aria-label={"Full box score for " + game.game_id + " " + game.game_date}
        onClick={() => {
          history.pushState({ ...history.state, nbaBox: true }, "");
          open(at);
        }}
      >
        Box score
      </button>
      {selected != null && (
        <Box
          games={games}
          index={selected}
          result={result}
          pageOnly={pageOnly}
          setIndex={(next) => {
            moved.current = next;
            open(next);
          }}
          close={close}
        />
      )}
    </span>
  );
}

export function Box({
  games,
  index,
  setIndex,
  result,
  close,
  pageOnly,
  continuation,
}: {
  games: Game[];
  index: number;
  setIndex: (i: number) => void;
  result: GameOrigin;
  close: () => void;
  pageOnly?: boolean;
  continuation?: {
    total: number;
    load: () => Promise<boolean>;
    loading: boolean;
    error?: string;
    retryAt?: number;
    changed?: boolean;
  };
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [tab, select] = useState<keyof typeof categories>("Traditional");
  const [first, chooseTeam] = useState<number>();
  const [attempt, retry] = useState(0);
  const [retryAt, delay] = useState<number>();
  const [changed, invalidate] = useState(false);
  const [box, setBox] = useState<GameBox>();
  const direction = useRef(0);
  const [error, fail] = useState("");
  const g = games[index],
    fields = categories[tab];
  // Match the exact selected evidence object. A game can contain several
  // actions, participants and even different stages of this calculation.
  const evidence =
    "records" in result
      ? result.records.find((item) => item.game === g)
      : undefined;
  const teams =
    box?.teams
      .slice()
      .sort(
        (a, b) => Number(b.id === g.team_id) - Number(a.id === g.team_id),
      ) ?? [];
  const order =
    first === teams[1]?.id && first !== undefined
      ? teams.slice().reverse()
      : teams;
  useLayoutEffect(() => {
    const el = ref.current!;
    el.showModal();
    const pop = () => close();
    window.addEventListener("popstate", pop);
    return () => {
      el.close();
      window.removeEventListener("popstate", pop);
    };
  }, [close]);
  useEffect(() => {
    const abort = new AbortController();
    const step = direction.current;
    const nearby = (step ? [step, 2 * step, 3 * step] : [1, -1])
      .map((offset) => games[index + offset])
      .filter(Boolean);
    fetchBox(
      g,
      result.request,
      result.generation,
      AbortSignal.any([abort.signal, AbortSignal.timeout(16000)]),
      false,
      nearby,
    )
      .then((b) => {
        if (!abort.signal.aborted) setBox(b);
      })
      .catch((e) => {
        if (!abort.signal.aborted) {
          delay(e instanceof ApiRequestError ? e.retryAt : undefined);
          invalidate(
            e instanceof ApiRequestError && e.code === "generation_changed",
          );
          fail(
            e.name === "TimeoutError"
              ? "Loading the game evidence timed out."
              : e.message,
          );
        }
      });
    return () => abort.abort();
  }, [g, result, attempt, games, index]);
  function change(i: number) {
    direction.current = Math.sign(i - index);
    setIndex(i);
    chooseTeam(undefined);
    fail("");
    setBox(undefined);
    ref.current?.scrollTo(0, 0);
  }
  const boundary = index + 1 === games.length && continuation;
  async function advance() {
    if (!boundary || (await boundary.load())) change(index + 1);
  }
  return (
    <dialog
      className="gameBox"
      ref={ref}
      aria-label="Game box score"
      onCancel={(e) => {
        e.preventDefault();
        e.stopPropagation();
        history.back();
      }}
    >
      <div className="spread">
        <button onClick={() => history.back()}>‹ Back to games</button>
        <div>
          <button
            aria-label="Previous game"
            disabled={!index || continuation?.loading}
            onClick={() => change(index - 1)}
          >
            ←
          </button>
          {index + 1} / {continuation?.total ?? games.length}
          {pageOnly && " on page"}
          <button
            aria-label="Next game"
            disabled={
              index === games.length - 1 &&
              (!boundary || boundary.loading || !!boundary.error)
            }
            onClick={advance}
          >
            →
          </button>
        </div>
      </div>
      {boundary && boundary.loading && (
        <p role="status">Loading the next games…</p>
      )}
      {boundary && boundary.error && (
        <p role="alert">
          {boundary.error}{" "}
          {!boundary.changed && (
            <RetryButton until={boundary.retryAt} onClick={advance} />
          )}
        </p>
      )}
      <small>
        {g.game_date} · {result.request.season_type} · Final
      </small>
      <h2>
        {g.team_abbr}{" "}
        {box?.teams.find((t) => t.id === g.team_id)?.stats.pts ??
          g.stats?.final_team_pts ??
          (!g.stats?.period ? g.stats?.team_pts : null) ??
          "…"}{" "}
        –{" "}
        {box?.teams.find((t) => t.id === g.opponent_team_id)?.stats.pts ??
          g.stats?.final_opp_pts ??
          (!g.stats?.period ? g.stats?.opp_pts : null) ??
          "…"}{" "}
        {g.opponent_team_abbr}
      </h2>
      <p>
        {g.player_name && g.player_name + " · "}
        {g.wl === "W" ? "Win" : "Loss"} · {g.venue}
      </p>
      {g.participants?.map((p) => (
        <p key={p.player_id}>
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
        </p>
      ))}
      <details>
        <summary>Why it counted</summary>
        {"caption" in result
          ? result.caption
          : describeScope(result.request, result.identities)}
        {g.stats?.period
          ? " · " + g.stats.period + " " + g.stats.period_result
          : ""}
        {Object.entries(g.stats || {})
          .filter(([key]) => key.startsWith("diff_") || key === "matched_test")
          .map(([k, v]) => (
            <span key={k}>
              {" "}
              · {k
                .replace("diff_", "Δ ")
                .replace("matched_test", "Matched")}{" "}
              {v}
            </span>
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
      </details>
      {error ? (
        <p role="alert">
          {error}{" "}
          {!changed && (
            <RetryButton
              until={retryAt}
              onClick={() => {
                fail("");
                retry(attempt + 1);
              }}
            />
          )}
        </p>
      ) : !box ? (
        <p role="status">Loading game…</p>
      ) : (
        <>
          {box.teams.every((t) => t.periods) ? (
            <table>
              <thead>
                <tr>
                  <th>Score</th>
                  {Object.keys(box.teams[0].periods!)
                    .sort((a, b) =>
                      a === "OT" ? 1 : b === "OT" ? -1 : a.localeCompare(b),
                    )
                    .map((k) => (
                      <th key={k}>{k === "OT" ? "OT total" : k}</th>
                    ))}
                </tr>
              </thead>
              <tbody>
                {teams.map((t) => (
                  <tr key={t.id}>
                    <th>{t.abbr}</th>
                    {Object.keys(t.periods!)
                      .sort((a, b) =>
                        a === "OT" ? 1 : b === "OT" ? -1 : a.localeCompare(b),
                      )
                      .map((k) => (
                        <td key={k}>{t.periods![k]}</td>
                      ))}
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <small>Quarter scores unavailable</small>
          )}
          <BoxParticipation
            key={g.game_id}
            box={box}
            game={g}
            scope={result.request}
            update={setBox}
          />
          <nav aria-label="Box score category">
            {(Object.keys(categories) as (keyof typeof categories)[]).map(
              (k) => (
                <button
                  key={k}
                  aria-pressed={tab === k}
                  onClick={() => select(k)}
                >
                  {k}
                </button>
              ),
            )}
          </nav>
          <nav className="teamOrder" aria-label="Show team first">
            <small>Show first</small>
            {teams.map((t) => (
              <button
                type="button"
                key={t.id}
                aria-pressed={order[0].id === t.id}
                onClick={() => chooseTeam(t.id)}
              >
                {t.abbr}
              </button>
            ))}
          </nav>
          {order.map((t) => (
            <section key={t.id}>
              <h3>
                {t.abbr} · {t.venue}
              </h3>
              <WideTable owner={t} label={t.abbr + " box score"}>
                <table>
                  <thead>
                    <tr>
                      <th>Player</th>
                      {fields.map((k) => (
                        <th key={k}>
                          <button
                            type="button"
                            aria-description={definition(k, "game")}
                          >
                            {gameLabel(k)}
                          </button>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {t.players
                      .filter((p) => p.participation !== "did_not_play")
                      .map((p) => (
                        <tr
                          key={p.id}
                          className={
                            p.id === g.player_id
                              ? "featured"
                              : g.participants?.some(
                                    (person) => person.player_id === p.id,
                                  )
                                ? "related"
                                : ""
                          }
                        >
                          <th>
                            {p.name} {p.role && <small>{p.role}</small>}
                          </th>
                          {p.participation === "played" ? (
                            fields.map((k) => (
                              <td key={k}>{boxCell(k, p.stats[k])}</td>
                            ))
                          ) : (
                            <td colSpan={fields.length}>
                              {p.side_disputed
                                ? "Team disputed"
                                : "Participation unverified"}
                            </td>
                          )}
                        </tr>
                      ))}
                    <tr>
                      <th>Team</th>
                      {fields.map((k) => (
                        <td key={k}>{boxCell(k, t.stats[k])}</td>
                      ))}
                    </tr>
                  </tbody>
                </table>
              </WideTable>
              {t.players.some((p) => p.participation === "did_not_play") && (
                <div className="boxAbsences">
                  {Object.entries(listings).map(([code, label]) => {
                    const names = t.players.filter(
                      (p) =>
                        p.participation === "did_not_play" &&
                        (p.listing ?? "did_not_play") === code,
                    );
                    if (!names.length) return null;
                    return (
                      <p key={code}>
                        <b>{label}</b>{" "}
                        {names.map((p, i) => (
                          <span key={p.id}>
                            {i > 0 && ", "}
                            {g.participants?.some(
                              (person) => person.player_id === p.id,
                            ) ? (
                              <strong>{p.name}</strong>
                            ) : (
                              p.name
                            )}
                          </span>
                        ))}
                      </p>
                    );
                  })}
                </div>
              )}
            </section>
          ))}
          <small>
            — unavailable or undefined ·{" "}
            {box.note || "Team totals come from the final box."}
          </small>
        </>
      )}
    </dialog>
  );
}

const logPageSize = 50;

export function GameLog({
  columns,
  games,
  metric,
  result,
  hide,
  view,
  onView,
}: {
  games: Game[];
  metric: string;
  columns?: string[];
  result: GameResult;
  hide: () => void;
  view?: LogView;
  onView?: (v: LogView) => void;
}) {
  const [local, setLocal] = usePresentation(games, "logView", defaultLog);
  const options = view ?? local;
  const { sort, asc, venue } = options;
  const [all, expand] = usePresentation(games, "all", false);
  const [offset, move] = usePresentation(games, "logOffset", 0);
  const [index, setIndex] = useState<number | null>(null);
  const [selected, mark] = usePresentation(games, "selected", "");
  const root = useRef<HTMLElement>(null);
  const opened = useRef("");
  const change = (next: Partial<LogView>) => {
    move(0);
    (onView ?? setLocal)({ ...options, ...next });
  };
  const fields = gameFields(result, metric, columns, sort);
  const list = orderedGames(games, options);
  const start = all && offset < list.length ? offset : 0;
  const visible = list.slice(start, start + (all ? logPageSize : 5));
  function open(i: number) {
    history.pushState({ ...history.state, nbaBox: true }, "");
    opened.current = list[i].game_id;
    setIndex(i);
    mark(list[i].game_id);
  }
  const close = useCallback(() => setIndex(null), []);
  useLayoutEffect(() => {
    if (index !== null || !opened.current) return;
    const changed = opened.current !== selected;
    opened.current = "";
    // A tap can come from anywhere in a row. Arrow navigation inside a box
    // can also cross a page boundary before the user returns to this log.
    const button = root.current?.querySelector<HTMLButtonElement>(
      'tr[aria-selected="true"] button',
    );
    focusGame(button, changed);
  }, [index, selected]);
  const paged = all && list.length > logPageSize;
  return (
    <>
      <section className="log" ref={root}>
        <div className="spread">
          <strong>Game log</strong>
          <small aria-live="polite">
            {paged && start + 1 + "–"}
            {start + visible.length} of {list.length}{" "}
            {list.length === 1 ? "game" : "games"}
          </small>
          <button onClick={hide}>Hide games</button>
        </div>
        {paged && (
          <div className="spread logPages">
            <button disabled={!start} onClick={() => move(start - logPageSize)}>
              Previous games
            </button>
            <button
              disabled={start + visible.length >= list.length}
              onClick={() => move(start + logPageSize)}
            >
              Next games
            </button>
          </div>
        )}
        {venue && (
          <p className="note">
            Showing {venue} games only. The original sample is unchanged.
          </p>
        )}
        {!list.length && <p>No games in this view.</p>}
        <WideTable owner={games} label="game log">
          <table>
            <thead>
              <tr>
                {["Date", "Opp", "Result", ...fields].map((k) => (
                  <th
                    key={k}
                    scope="col"
                    className={k === metric ? "featured" : ""}
                    aria-sort={
                      sort === k ? (asc ? "ascending" : "descending") : "none"
                    }
                  >
                    <button
                      aria-description={
                        k === "Result"
                          ? "Result · Sort by the signed score margin"
                          : fields.includes(k)
                            ? definition(k, "game")
                            : undefined
                      }
                      onClick={() => {
                        change({ sort: k, asc: sort === k ? !asc : false });
                      }}
                    >
                      {fields.includes(k) ? gameLabel(k) : k}
                      {sort === k ? (asc ? " ↑" : " ↓") : ""}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((g, i) => (
                <tr
                  key={g.game_id}
                  data-game={g.game_id}
                  aria-selected={selected === g.game_id}
                  onClick={() => open(start + i)}
                >
                  <td>
                    <button
                      aria-label={"Open game " + g.game_id + " " + g.game_date}
                      onClick={(e) => {
                        e.stopPropagation();
                        open(start + i);
                      }}
                    >
                      {new Date(g.game_date + "T12:00").toLocaleDateString(
                        "en-US",
                        { month: "short", day: "numeric" },
                      )}
                    </button>
                  </td>
                  <td>
                    {g.venue === "away" ? "@" : g.venue === "home" ? "vs" : "·"}{" "}
                    {g.opponent_team_abbr}
                  </td>
                  <td>
                    <b data-result={g.wl}>{g.wl}</b> {g.stats?.team_pts ?? "—"}–
                    {g.stats?.opp_pts ?? "—"}
                  </td>
                  {fields.map((k) => (
                    <td key={k} className={k === metric ? "featured" : ""}>
                      {gameCell(g, k)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </WideTable>
        <div className="spread">
          <select
            aria-label="Filter log by venue"
            value={venue}
            onChange={(e) => change({ venue: e.target.value })}
          >
            <option value="">All venues</option>
            <option value="home">Home</option>
            <option value="away">Away</option>
          </select>
          {list.length > 5 && (
            <button
              onClick={() => {
                move(0);
                expand(!all);
              }}
            >
              {all ? "Show fewer" : "Show all " + list.length + " games"}
            </button>
          )}
        </div>
      </section>
      {index != null && (
        <Box
          games={list}
          result={result}
          index={index}
          setIndex={(i) => {
            if (i >= 5) expand(true);
            move(Math.floor(i / logPageSize) * logPageSize);
            setIndex(i);
            mark(list[i].game_id);
          }}
          close={close}
        />
      )}
    </>
  );
}
