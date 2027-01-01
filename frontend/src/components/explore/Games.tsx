import { createPortal } from "react-dom";
import useDetailHistory from "../../hooks/useDetailHistory";
import { useAnswerPending } from "../../hooks/useSearch";
import Icon from "./Icon";
import { useLogGeometry } from "./logGeometry";
import { logColumns } from "./logColumns";
import { artSeason } from "../../lib/artwork";
import Art from "./Art";
import WideTable from "./WideTable";
import BoxParticipation from "./BoxParticipation";
import { definition } from "./boardColumns";
import RetryButton from "../RetryButton";
import { ApiRequestError } from "../../api/requestError";
import usePresentation from "../../hooks/usePresentation";
import {
  useCallback,
  useLayoutEffect,
  useMemo,
  useEffect,
  useRef,
  useState,
} from "react";
import { fetchBox, type GameBox } from "../../api/client";
import type { Game } from "../../api/search";
import GameScore, { GameList, type GameOrigin } from "./GameScore";
import { Categories, type Category, BoxRoster, TeamOrder } from "./BoxRoster";
import "./game.css";
import type { Continuation } from "./useGameLogs";
import { focusGame } from "../../lib/gameFocus";

import {
  logPageSize,
  finalScore,
  orderedGames,
  defaultLog,
  type LogView,
} from "./logs";
export function BoxLink({
  result,
  games,
  game,
  onReturn,
  compact,
  pageOnly,
}: {
  result: GameOrigin;
  games: Game[];
  game: Game;
  compact?: boolean;
  onReturn?: (index: number) => void;
  pageOnly?: boolean;
}) {
  const pending = useAnswerPending();
  const [selected, open] = useState<number | null>(null);
  const at = games.indexOf(game);
  const moved = useRef<number | undefined>(undefined);
  const lastGame = useRef<string | undefined>(undefined);
  const close = useCallback(() => {
    open(null);
    if (moved.current != null && moved.current !== at)
      onReturn?.(moved.current);
    moved.current = undefined;
  }, [onReturn, at]);
  const remember = useDetailHistory("nbaBox", (id: string) => {
    if (pending || at < 0 || id !== game.game_id) return false;
    const target = lastGame.current ?? id;
    const next =
      target === id ? at : games.findIndex((g) => g.game_id === target);
    if (next < 0) return false;
    moved.current = next;
    open(next);
    return true;
  });
  if (at < 0 || !/^00[24]\d{7}$/.test(game.game_id)) return null;
  return (
    <span className="explore">
      <button
        type="button"
        disabled={pending}
        className="boxLink"
        data-box-entry={at}
        aria-label={"Full box score for " + game.game_id + " " + game.game_date}
        onClick={() => {
          lastGame.current = game.game_id;
          remember(game.game_id);
          open(at);
        }}
      >
        {compact ? "Box" : "Box score"}
      </button>
      {/* Table cells can impose nowrap, sticky headers and widths on the box.
          Keep the same React owner and history entry outside the table. */}
      {selected != null &&
        createPortal(
          <div className="explore">
            <Box
              games={games}
              index={selected}
              result={result}
              pageOnly={pageOnly}
              setIndex={(next) => {
                lastGame.current = games[next].game_id;
                moved.current = next;
                open(next);
              }}
              close={close}
            />
          </div>,
          document.body,
        )}
    </span>
  );
}

export function Box({
  sourceLabel,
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
  sourceLabel?: string;
  pageOnly?: boolean;
  continuation?: Continuation;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [tab, select] = useState<Category>("Traditional");
  const [first, chooseTeam] = useState<number>();
  const [attempt, retry] = useState(0);
  const [retryAt, delay] = useState<number>();
  const [changed, invalidate] = useState(false);
  const [box, setBox] = useState<GameBox>();
  const direction = useRef(0);
  const [error, fail] = useState("");
  const g = games[index];
  const body = useRef<HTMLDivElement>(null);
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
  // A rejected continuation can remove the entire log, including this
  // dialog. Retire only our own still-current history entry. A normal Back
  // already did that, and a development effect replay leaves the node mounted.
  useEffect(() => {
    const dialog = ref.current!;
    const entry = history.state;
    return () => {
      if (!dialog.isConnected && entry?.nbaBox && history.state === entry)
        history.back();
    };
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    const step = direction.current;
    const nearby = (step ? [step, 2 * step, 3 * step] : [1, -1])
      .map((offset) => games[index + offset])
      .filter(Boolean);
    // A dialog can be torn down before its first effect settles (including
    // the development mount check). Don't issue a box read for a closed one.
    queueMicrotask(() => {
      if (abort.signal.aborted) return;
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
    });
    return () => abort.abort();
  }, [g, result, attempt, games, index]);
  function change(i: number) {
    direction.current = Math.sign(i - index);
    setIndex(i);
    chooseTeam(undefined);
    fail("");
    setBox(undefined);
    body.current?.scrollTo?.(0, 0);
  }
  const boundary = index + 1 === games.length && continuation;
  async function advance() {
    if (boundary && !(await boundary.load())) return;
    if (ref.current?.open) change(index + 1);
  }
  return (
    <dialog
      className="gameBox finalBox"
      ref={ref}
      aria-label="Game box score"
      onCancel={(e) => {
        e.preventDefault();
        e.stopPropagation();
        history.back();
      }}
    >
      <div className="spread boxHeader">
        <button onClick={() => history.back()}>
          <Icon name="back" size={16} /> Back to games
        </button>
        <div>
          <button
            aria-label="Previous game"
            disabled={!index || continuation?.loading}
            onClick={() => change(index - 1)}
          >
            <Icon name="back" size={16} />
          </button>
          {index + 1} of {continuation?.total ?? games.length}
          {pageOnly && " on page"}
          <button
            aria-label="Next game"
            disabled={
              index === games.length - 1 &&
              (!boundary || boundary.loading || !!boundary.error)
            }
            onClick={advance}
          >
            <Icon name="forward" size={16} />
          </button>
        </div>
      </div>
      <GameList
        games={games}
        index={index}
        result={result}
        choose={change}
        disabled={continuation?.loading}
      />
      <div className="boxBody" ref={body}>
        {sourceLabel && <div className="boxOrigin">{sourceLabel}</div>}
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
        <GameScore g={g} teams={teams} result={result} />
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
            <TeamOrder
              season={artSeason(result.request, g.stats?.season)}
              teams={teams}
              first={order[0].id}
              choose={chooseTeam}
            />
            <Categories tab={tab} select={select} />
            {order.map((t) => (
              <BoxRoster
                season={artSeason(result.request, g.stats?.season)}
                key={t.id}
                g={g}
                t={t}
                tab={tab}
              />
            ))}
            <BoxParticipation
              key={g.game_id}
              box={box}
              game={g}
              scope={result.request}
              update={setBox}
            />
            <small>
              — unavailable or undefined ·{" "}
              {box.note || "Team totals come from the final box."}
            </small>
          </>
        )}
      </div>
    </dialog>
  );
}

export function GameLog({
  sourceLabel,
  confirmedOnly,
  matching,
  plotted,
  columns,
  games,
  metric,
  result,
  hide,
  action,
  progress,
  details,
  overview,
  continuation,
  view,
  onView,
}: {
  games: Game[];
  sourceLabel?: string;
  confirmedOnly?: boolean;
  matching?: Set<Game>;
  plotted?: boolean;
  metric: string;
  columns?: string[];
  result: GameOrigin;
  hide?: () => void;
  action?: React.ReactNode;
  progress?: React.ReactNode;
  details?: React.ReactNode;
  overview?: () => void;
  continuation?: Continuation;
  view?: LogView;
  onView?: (v: Partial<LogView>) => void;
}) {
  // Study games are mapped from stable verified records on each return.
  const owner = "caption" in result ? result.records : games;
  const [local, setLocal] = usePresentation(owner, "logView", defaultLog);
  const options = view ?? local;
  const { sort, asc, venue, expanded: all = false, offset = 0 } = options;
  function update(patch: Partial<LogView>) {
    if (onView) onView(patch);
    else setLocal((v) => ({ ...v, ...patch }));
  }
  const [index, setIndex] = useState<number | null>(null);
  const [selected, mark] = usePresentation(owner, "selected", "");
  const root = useRef<HTMLElement>(null);
  const opened = useRef("");
  const viewed = useRef("");
  const locked = useAnswerPending() || continuation?.moving;
  async function change(next: Partial<LogView>, complete = true) {
    const patch = { offset: 0, ...next };
    if (continuation?.move) return continuation.move(patch, complete);
    if (!continuation || (await continuation.load(complete))) update(patch);
  }
  const [showLine, setLine] = usePresentation(owner, "logColumns", false);
  const study = "caption" in result;
  const grid = useMemo(
    () =>
      logColumns(
        "caption" in result ? undefined : result,
        games,
        metric,
        columns,
        sort,
        plotted,
        "caption" in result ? result.request : undefined,
      ),
    [result, games, metric, columns, sort, plotted],
  );
  const { period } = grid;
  const full = grid.keys;
  const initial = grid.recordKeys ?? full;
  const compact =
    !overview &&
    (study || !columns) &&
    full.length > Math.min(initial.length, grid.compact);
  const preferred = compact
    ? showLine
      ? full
      : initial.slice(0, grid.compact)
    : initial;
  const fields =
    full.includes(sort) && !preferred.includes(sort)
      ? [...preferred.slice(0, -1), sort]
      : preferred;
  useLogGeometry(
    root,
    fields,
    !details &&
      !overview &&
      !grid.matchup &&
      !fields.some((k) => grid.field(k).owner),
  );
  const years =
    result.request.end_season &&
    result.request.end_season !== result.request.season;
  const [includeAll, include] = usePresentation(
    owner,
    "showAllEligible",
    false,
  );
  const filters = matching && matching.size > 0 && matching.size < games.length;
  const list = useMemo(
    () =>
      orderedGames(
        filters && !includeAll
          ? games.filter((game) => matching.has(game))
          : games,
        options,
        grid.sortValue,
      ),
    [filters, includeAll, matching, games, options, grid],
  );
  const total = continuation?.total ?? list.length;
  // A single-game ranking has no second venue to filter. A log
  // narrowed to one row still needs its control to restore all games.
  const oneGame =
    (study
      ? result.request.by?.includes("game")
      : !!result.rows?.[0]?.group?.game) &&
    !venue &&
    games.length === 1 &&
    total === 1;
  const start = all && !overview && offset < list.length ? offset : 0;
  const visible = list.slice(
    start,
    start + (overview ? 3 : all ? logPageSize : 5),
  );
  function enterBox(i: number) {
    opened.current = list[i].game_id;
    setIndex(i);
    mark(list[i].game_id);
  }
  const remember = useDetailHistory("nbaBox", (id: string) => {
    const at = visible.findIndex((g) => g.game_id === (viewed.current || id));
    // A hidden profile tab keeps its log mounted to preserve the cursor.
    // Opening a modal inside it would make the visible tab inert.
    if (
      locked ||
      at < 0 ||
      details ||
      !root.current ||
      root.current.closest("[hidden]")
    )
      return false;
    enterBox(start + at);
    return true;
  });
  function open(i: number) {
    if (locked || !list[i]) return;
    remember(list[i].game_id);
    enterBox(i);
  }
  const close = useCallback(() => {
    mark(viewed.current);
    setIndex(null);
  }, [mark]);
  useLayoutEffect(() => {
    // At a page boundary the original click handler closes over the old
    // list. Remember the game actually rendered after the page arrives.
    if (index !== null) {
      viewed.current = list[index].game_id;
      return;
    }
    if (!opened.current) return;
    const changed = opened.current !== selected;
    opened.current = "";
    // A tap can come from anywhere in a row. Arrow navigation inside a box
    // can also cross a page boundary before the user returns to this log.
    const button = root.current?.querySelector<HTMLButtonElement>(
      'tr[aria-selected="true"] button',
    );
    focusGame(button, changed);
  }, [index, selected, list]);
  const shownTotal = details ? (continuation?.total ?? games.length) : total;
  const paged = !overview && all && total > logPageSize;
  function advance() {
    const next = start + logPageSize;
    if (continuation && next + logPageSize > list.length)
      void change({ offset: next }, false);
    else update({ offset: next });
  }
  function rows() {
    return (
      <>
        {filters && (
          <div className="logSamples" role="group" aria-label="Games to show">
            {[false, true].map((allGames) => (
              <button
                type="button"
                key={String(allGames)}
                aria-pressed={includeAll === allGames}
                onClick={() => {
                  if (includeAll === allGames) return;
                  update({ offset: 0, expanded: false });
                  include(allGames);
                }}
              >
                {allGames
                  ? "All games (" + games.length + ")"
                  : "Matching (" + matching.size + ")"}
              </button>
            ))}
          </div>
        )}
        {matching?.size === 0 && (
          <p className="note">No matches. Showing the games checked.</p>
        )}
        {paged && (
          <div className="spread logPages">
            <button
              disabled={!start || continuation?.moving}
              onClick={() => update({ offset: start - logPageSize })}
            >
              Previous games
            </button>
            <button
              disabled={
                start + visible.length >= total ||
                continuation?.loading ||
                !!continuation?.error
              }
              onClick={advance}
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
        {grid.teamOnly && (
          <p className="note">
            Team totals shown. Open a game for the player’s box score.
          </p>
        )}
        {!!grid.unavailable.length && (
          <p className="note">
            {grid.unavailable.join(", ")} unavailable for games marked with a
            dash. Open a game to check its box score.
          </p>
        )}
        {!list.length && <p>No games in this view.</p>}
        <WideTable owner={owner} label="game log">
          <table
            data-result-column={!overview || sort === "Result" || undefined}
            data-dense={fields.length > 3 || undefined}
            data-years={years || undefined}
          >
            <colgroup>
              {[
                "Date",
                "Opp",
                ...(overview && sort !== "Result" ? [] : ["Result"]),
                ...fields,
              ].map((key) => (
                <col key={key} />
              ))}
            </colgroup>
            <thead>
              <tr>
                {[
                  "Date",
                  "Opp",
                  ...(overview && sort !== "Result" ? [] : ["Result"]),
                  ...fields,
                ].map((k) => (
                  <th
                    key={k}
                    scope="col"
                    className={grid.field(k).featured ? "featured" : ""}
                    aria-sort={
                      sort === k ? (asc ? "ascending" : "descending") : "none"
                    }
                  >
                    <button
                      disabled={continuation?.loading}
                      aria-label={
                        fields.includes(k) && grid.field(k).owner
                          ? grid.field(k).title +
                            (sort === k ? (asc ? " ↑" : " ↓") : "")
                          : undefined
                      }
                      aria-description={
                        k === "Opp" && grid.matchup
                          ? "Sort by opponent"
                          : k === "Result"
                            ? "Result · Sort by the signed score margin"
                            : fields.includes(k)
                              ? definition(grid.field(k).stat, "game")
                              : undefined
                      }
                      onClick={() => {
                        change({ sort: k, asc: sort === k ? !asc : false });
                      }}
                    >
                      {fields.includes(k) ? (
                        <>
                          {grid.field(k).owner && (
                            <span className="gameOwner">
                              {grid.field(k).owner}{" "}
                            </span>
                          )}
                          {grid.field(k).label}
                        </>
                      ) : k === "Opp" && grid.matchup ? (
                        "Matchup"
                      ) : k === "Result" && period ? (
                        "Final"
                      ) : (
                        k
                      )}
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
                  data-match={
                    filters && includeAll ? matching.has(g) : undefined
                  }
                  aria-disabled={locked || undefined}
                  aria-selected={selected === g.game_id}
                  onClick={() => open(start + i)}
                >
                  <td>
                    <button
                      disabled={locked}
                      aria-haspopup="dialog"
                      title={
                        "Box score · " +
                        g.game_date +
                        " · " +
                        g.team_abbr +
                        " vs " +
                        g.opponent_team_abbr
                      }
                      aria-label={"Open game " + g.game_id + " " + g.game_date}
                      aria-description={
                        [
                          "Box score · " +
                            g.team_abbr +
                            " vs " +
                            g.opponent_team_abbr,
                          sourceLabel,
                          grid.matchup && "Played for " + g.team_abbr,
                          g.venue === "neutral" && "Neutral site",
                          filters &&
                            includeAll &&
                            (matching.has(g)
                              ? "Met the condition"
                              : "Did not meet the condition"),
                        ]
                          .filter(Boolean)
                          .join(" · ") || undefined
                      }
                      onClick={(e) => {
                        e.stopPropagation();
                        open(start + i);
                      }}
                    >
                      {new Date(g.game_date + "T12:00").toLocaleDateString(
                        "en-US",
                        { month: "short", day: "numeric" },
                      )}
                      {years && (
                        <span className="gameYear">
                          {" "}
                          {g.game_date.slice(0, 4)}
                        </span>
                      )}
                    </button>
                  </td>
                  <td>
                    {grid.matchup && (
                      <span className="gameOwner">{g.team_abbr} </span>
                    )}
                    {g.venue === "away"
                      ? "@ "
                      : g.venue === "home"
                        ? "vs "
                        : null}
                    <Art
                      compact
                      team={g.opponent_team_abbr}
                      teamId={g.opponent_team_id}
                      season={artSeason(result.request, g.stats?.season)}
                    />{" "}
                    {g.opponent_team_abbr}
                    {g.venue === "neutral" && (
                      <span className="neutralSite">Neutral</span>
                    )}
                  </td>
                  {(!overview || sort === "Result") && (
                    <td
                      className={
                        grid.field("Result").featured ? "featured" : ""
                      }
                    >
                      <b data-result={g.wl}>{g.wl}</b>{" "}
                      <span className="finalScore">{finalScore(g)}</span>
                    </td>
                  )}
                  {fields.map((k) => (
                    <td
                      key={k}
                      className={grid.field(k).featured ? "featured" : ""}
                    >
                      {grid.cell(g, k)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </WideTable>
        {!overview && (!oneGame || compact) && (
          <div className="spread logFoot">
            {!oneGame && (
              <label className="venueChoice">
                {venue
                  ? venue.charAt(0).toUpperCase() + venue.slice(1)
                  : "Venue"}{" "}
                <Icon name="down" size={13} />
                <select
                  aria-label="Filter log by venue"
                  value={venue}
                  disabled={continuation?.loading}
                  onChange={(e) => change({ venue: e.target.value })}
                >
                  <option value="">All venues</option>
                  <option value="home">Home</option>
                  <option value="away">Away</option>
                  {(venue === "neutral" ||
                    games.some((g) => g.venue === "neutral")) && (
                    <option value="neutral">Neutral</option>
                  )}
                </select>
              </label>
            )}
            {total > 5 && (
              <button
                disabled={continuation?.loading}
                onClick={() => {
                  if (!all && continuation && list.length < logPageSize)
                    void change({ expanded: true }, false);
                  else update({ offset: 0, expanded: !all });
                }}
              >
                {all ? "Show fewer" : "Show all " + total + " games"}
              </button>
            )}
            {compact && (
              <button
                type="button"
                className="moreFields"
                aria-expanded={showLine}
                onClick={() => setLine(!showLine)}
              >
                {showLine ? "Fewer stats" : "More stats"}
              </button>
            )}
          </div>
        )}
      </>
    );
  }
  return (
    <>
      <section className={overview ? "log previewLog" : "log"} ref={root}>
        {overview ? (
          <div className="spread">
            <strong>
              {sort === "Date" && !asc ? "Latest games" : "Game preview"}
            </strong>
            <button onClick={overview}>
              All {total} {total === 1 ? "game" : "games"}{" "}
              <Icon name="forward" size={13} />
            </button>
          </div>
        ) : (
          <div className="spread">
            <strong>
              {period && period + " · "}
              {details
                ? !study &&
                  result.rows?.[0]?.group?.game &&
                  result.rows.length > 1
                  ? "Ranking"
                  : "Stat line"
                : "Game log"}
            </strong>
            <small aria-live="polite">
              {!details && paged && start + 1 + "–"}
              {!details && !oneGame && start + visible.length + " of "}
              {shownTotal}{" "}
              {confirmedOnly ||
              (!study && !result.complete && result.rows?.[0]?.group?.game)
                ? "confirmed "
                : ""}
              {shownTotal === 1 ? "game" : "games"}
            </small>
            {hide ? (
              <button
                className="hideLog"
                aria-description={sourceLabel}
                onClick={hide}
              >
                Hide games <Icon name="up" size={14} />
              </button>
            ) : (
              action
            )}
          </div>
        )}
        {!details && !overview && (
          <small className="boxCue">Select a game for its box score</small>
        )}
        {progress}
        {details ?? rows()}
      </section>
      {index != null && (
        <Box
          sourceLabel={
            sourceLabel ?? list[index].player_name ?? list[index].team_abbr
          }
          continuation={continuation}
          games={list}
          result={result}
          index={index}
          setIndex={(i) => {
            if (i >= 3 && overview) overview();
            update({
              offset: Math.floor(i / logPageSize) * logPageSize,
              expanded: all || i >= 5,
            });
            setIndex(i);
          }}
          close={close}
        />
      )}
    </>
  );
}
