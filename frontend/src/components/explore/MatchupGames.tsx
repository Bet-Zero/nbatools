import { amount } from "../../lib/resultDisplay";
import { shortDate } from "../../lib/displayDates";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { runSearch } from "../../api/client";
import { ApiRequestError } from "../../api/requestError";
import type { Game, GameRequest, GameResult } from "../../api/search";
import { extend } from "../../lib/collection";
import { focusGame } from "../../lib/gameFocus";
import { teamName, matchupStat as measure } from "../../lib/search";
import ResultActions from "../ResultActions";
import RetryButton from "../RetryButton";
import useDetailHistory from "../../hooks/useDetailHistory";
import { useAnswerPending } from "../../hooks/useSearch";
import { Box } from "./Games";

const pageSize = 50;

export default function Details({
  result,
  drill,
  opponent,
  closeDetails,
}: {
  result: GameResult;
  drill: number;
  opponent?: number;
  closeDetails: () => void;
}) {
  const pendingAnswer = useAnswerPending();
  const [offset, page] = useState(0),
    [issue, fail] = useState(""),
    [batch, set] = useState<GameResult>(),
    [loading, wait] = useState(false),
    [game, select] = useState<number | null>(null);
  const [attempt, retry] = useState(0);
  const [retryAt, delay] = useState<number>();
  const [changed, invalidate] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const list = useRef<HTMLElement>(null);
  const last = useRef<number | null>(null);
  const original = useRef<number | undefined>(undefined);
  const [selected, mark] = useState<number>();
  const focus = useRef(false);
  const close = useCallback(() => {
    pending.current?.abort();
    pending.current = null;
    wait(false);
    select(null);
    if (last.current != null) {
      mark(last.current);
      focus.current = true;
      page(Math.floor(last.current / pageSize) * pageSize);
    }
  }, []);
  useLayoutEffect(() => {
    if (!focus.current || game != null) return;
    focus.current = false;
    const button = list.current?.querySelector<HTMLButtonElement>(
      '[data-game-index="' + last.current + '"]',
    );
    focusGame(button, last.current !== original.current);
  }, [offset, game]);
  const heading = useRef<HTMLHeadingElement>(null);
  const row = result.rows[drill - result.offset];
  const frequency =
    result.request.matchup?.kind === "frequency"
      ? result.request.matchup
      : undefined;
  const label = frequency
    ? row.label
    : row.team_id
      ? teamName(result.identities, row.team_id) +
        (opponent
          ? " vs " + teamName(result.identities, opponent)
          : result.request.team_ids?.length === 2
            ? " vs " +
              teamName(
                result.identities,
                result.request.team_ids.find((id) => id !== row.team_id)!,
              )
            : " vs group")
      : row.label;
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    // A cell is exactly the selected team's row in a two-member group.
    // Restrict before paging so a meeting outside the first page cannot disappear.
    const pair: [number, number] | null =
      opponent && row.team_id ? [row.team_id, opponent] : null;
    const m = result.request.matchup;
    const request: GameRequest = pair
      ? m?.kind === "matrix" && m.ranking
        ? { ...result.request, matchup: { ...m, pair } }
        : { ...result.request, team_ids: pair }
      : result.request;
    const cell = result.matchup?.cells?.find(
      (c) => c.team === row.team_id && c.opponent === opponent,
    );
    const expected = cell ? cell.wins + cell.losses : row.sample.performances;
    const start = setTimeout(() => {
      runSearch(
        {
          request,
          generation: result.generation,
          drill: pair ? 0 : drill,
          offset: 0,
          page_size: pageSize,
        },
        AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
      )
        .then((r) => {
          if (controller.signal.aborted) return;
          if (
            "view" in r ||
            r.generation !== result.generation ||
            r.offset !== 0 ||
            r.drill !== (pair ? 0 : drill) ||
            r.has_more !== expected > pageSize ||
            r.cutoff !== result.cutoff ||
            r.rows[0]?.team_id !== row.team_id ||
            r.rows[0].sample.performances !== expected ||
            !Array.isArray(r.rows[0].value) ||
            r.rows[0].value.length !== Math.min(expected, pageSize) ||
            r.rows[0].game_ids.length !== r.rows[0].value.length ||
            new Set(r.rows[0].game_ids).size !== r.rows[0].value.length ||
            r.rows[0].value.some(
              (g, i) =>
                g.game_id !== r.rows[0].game_ids[i] ||
                (row.team_id && g.team_id !== row.team_id) ||
                (opponent && g.opponent_team_id !== opponent),
            )
          )
            throw Error("This selection changed. Run the question again.");
          set(r);
        })
        .catch((e) => {
          if (!controller.signal.aborted) {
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
    }, 0);
    return () => {
      clearTimeout(start);
      controller.abort();
      pending.current?.abort();
    };
  }, [result, drill, attempt, opponent, row]);
  const games = batch?.rows[0].value as Game[] | undefined;
  const total = batch?.rows[0].sample.performances ?? 0;
  // Keep the verified prefix for Back and full exports. The visible page
  // remains a separate scope for page-only files and reproducible links.
  const visible = useMemo(() => {
    if (!batch || !games) return;
    const value = games.slice(offset, offset + pageSize);
    return {
      ...batch,
      offset,
      has_more: offset + value.length < total,
      rows: [
        {
          ...batch.rows[0],
          value,
          game_ids: value.map((g) => g.game_id),
        },
      ],
    };
  }, [batch, games, offset, total]);
  async function more() {
    if (
      !batch ||
      pending.current ||
      changed ||
      (retryAt && Date.now() < retryAt)
    )
      return false;
    const controller = new AbortController();
    pending.current = controller;
    wait(true);
    fail("");
    try {
      const next = await extend(
        batch,
        AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
      );
      if (controller.signal.aborted || "view" in next) return false;
      set(next);
      return true;
    } catch (e) {
      if (!controller.signal.aborted) {
        delay(e instanceof ApiRequestError ? e.retryAt : undefined);
        invalidate(
          e instanceof ApiRequestError && e.code === "generation_changed",
        );
        fail(
          e instanceof ApiRequestError
            ? e.message
            : "Could not load the next games.",
        );
      }
      return false;
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        wait(false);
      }
    }
  }
  const remember = useDetailHistory("nbaBox", (originalGame: string) => {
    if (
      loading ||
      pendingAnswer ||
      last.current == null ||
      original.current == null ||
      games?.[original.current]?.game_id !== originalGame ||
      !games[last.current]
    )
      return false;
    select(last.current);
    return true;
  });
  async function nextPage() {
    if (!games) return;
    if (offset + pageSize < games.length || (await more())) {
      page(offset + pageSize);
      heading.current?.focus({ preventScroll: true });
    }
  }
  return (
    <section className="subpanel pairedLog" ref={list}>
      <div className="spread">
        <h3 ref={heading} tabIndex={-1}>
          {label}
          {frequency && !frequency.band && result.request.group_by !== "team"
            ? " · " + amount(row.sample.performances)
            : " · Supporting games"}
        </h3>
        <button onClick={closeDetails}>Close</button>
      </div>
      {frequency && (
        <p className="note">
          {frequency.denominator === "all"
            ? "Winner shown first. A hit means the winner met the condition."
            : "The team that met the condition is shown first."}{" "}
          Differences are for the first team minus its opponent.
        </p>
      )}
      {issue && !batch ? (
        <p role="alert">
          {issue}{" "}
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
      ) : !batch || !visible || !games ? (
        <p role="status">Loading games…</p>
      ) : (
        <>
          {visible.rows[0].value.map((g, i) => (
            <div key={g.game_id}>
              <button
                data-game-index={offset + i}
                aria-current={selected === offset + i}
                disabled={pendingAnswer || loading}
                onClick={() => {
                  remember(g.game_id);
                  original.current = last.current = offset + i;
                  select(offset + i);
                }}
              >
                <small>{shortDate(g.game_date)}</small> · {g.team_abbr} {g.pts}–
                {g.stats?.opp_pts} {g.opponent_team_abbr} ·{" "}
                <b data-result={g.wl}>{g.wl}</b>
                {g.stats?.prior_rank != null && (
                  <small>
                    {" "}
                    · Entering #{g.stats.prior_rank} ({g.stats.prior_wins}–
                    {g.stats.prior_losses}) vs #{g.stats.opp_prior_rank} (
                    {g.stats.opp_prior_wins}–{g.stats.opp_prior_losses})
                  </small>
                )}
                {frequency?.denominator === "all" &&
                  g.stats?.matched_test != null &&
                  (g.stats.matched_test ? " · Hit" : " · Miss")}{" "}
                {Object.entries(g.stats || {})
                  .filter(([k]) => k.startsWith("diff_"))
                  .map(
                    ([k, v]) =>
                      " · Δ" +
                      measure(k.slice(5)) +
                      " " +
                      (typeof v === "number" && v > 0 ? "+" : "") +
                      (v ?? "Unknown"),
                  )}
              </button>
            </div>
          ))}
          {!games.length && <p>No verified games.</p>}
          {game == null && loading && (
            <p role="status">Loading the next games…</p>
          )}
          {game == null && issue && offset + pageSize >= games.length && (
            <p role="alert">
              {issue}{" "}
              {!changed && <RetryButton until={retryAt} onClick={nextPage} />}
            </p>
          )}
          {(offset > 0 || visible.has_more) && (
            <div className="spread">
              <button
                disabled={!offset || loading}
                onClick={() => {
                  page(offset - pageSize);
                  heading.current?.focus({ preventScroll: true });
                }}
              >
                Previous
              </button>
              {offset + 1}–{offset + visible.rows[0].value.length} of{" "}
              {batch.rows[0].sample.performances}
              <button
                disabled={
                  !visible.has_more ||
                  loading ||
                  (!!issue && offset + pageSize >= games.length)
                }
                onClick={nextPage}
              >
                Next
              </button>
            </div>
          )}
          {game != null && (
            <Box
              games={games}
              result={batch}
              index={game}
              setIndex={(i) => {
                last.current = i;
                select(i);
              }}
              continuation={
                batch.has_more
                  ? {
                      total,
                      load: more,
                      loading,
                      error: issue,
                      retryAt,
                      changed,
                    }
                  : undefined
              }
              close={close}
            />
          )}
          <ResultActions
            result={visible}
            collected={batch}
            graphic={
              label + " · " + batch.rows[0].sample.performances + " games"
            }
          />
        </>
      )}
    </section>
  );
}
