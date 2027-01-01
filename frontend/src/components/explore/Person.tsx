import { club } from "./leader";
import LogProgress from "./LogProgress";
import {
  PlayerRecap,
  PlayerHeading,
  PlayerBars,
  PlayerStats,
  PlayerComparison,
} from "./PlayerViews";
import { Settings } from "../../hooks/preferences";
import Icon from "./Icon";
import CoverageNote from "./CoverageNote";
import RetryButton from "../RetryButton";
import {
  useContext,
  type CSSProperties,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { GameRequest, Metric } from "../../api/search";
import { describeScope, seasonSpan } from "../../lib/search";
import { plural } from "../../lib/resultDisplay";
import { useLogConsumer, type GameLogs } from "./useGameLogs";
import {
  gameLabel,
  gameValue,
  logMetric,
  defaultLog,
  type SampleRow,
} from "./logs";
import { ShareGames } from "./Share";
import { GameLog } from "./Games";
import { name, type Column } from "./boardColumns";

type Props = {
  item: SampleRow;
  cols: Column[];
  peers: SampleRow[];
  total: number;
  close: () => void;
  more: () => void;
  busy: boolean;
  error: string;
  retryAt?: number;
  incomplete: boolean;
  openSearch: (q: GameRequest) => void;
  refresh: () => void;
  wording: string;
  startStats?: boolean;
  startGames?: boolean;
  source: GameLogs;
};
export default function Person({
  item,
  cols,
  peers,
  total,
  close,
  more,
  busy,
  error,
  retryAt,
  incomplete,
  openSearch,
  refresh,
  wording,
  source,
  startStats,
  startGames,
}: Props) {
  const { row, result, label } = item;
  const logKey = item.key ?? label;
  const q = result.request;
  const [full, expand] = useState(() => !!history.state?.full),
    [view, change] = useState(
      startStats ? "Stats" : startGames ? "Game log" : "Overview",
    );
  const [peer, compare] = useState<number>();
  const others = peers.filter((x) => x.drill !== item.drill);
  const other = (others.find((x) => x.drill === peer) ?? others[0])?.row;
  const modal = useRef<HTMLDialogElement>(null);
  const pending = useRef<() => void>(undefined);
  const [preview, filter] = useState(false);
  const [sharing, share] = useState(false);
  const { start, stop } = useLogConsumer();
  function stopShare() {
    stop();
    share(false);
  }
  const [hidden, hide] = useState(false);
  const metric = logMetric(result);
  const { accent } = useContext(Settings);
  const stride =
    metric === "pts" || metric === "minutes"
      ? 5
      : metric === "ast" || metric === "reb"
        ? 2
        : 1;
  const typical = row.line?.[metric];
  const [threshold, limit] = useState(
    typical == null
      ? stride * 3
      : Math.max(3, Math.round(typical / stride)) * stride,
  );
  const [custom, setCustom] = useState(false);
  const {
    games,
    partial,
    error: logError,
    view: sharedView = defaultLog,
  } = source.logs[logKey] ?? {};
  // A temporary local threshold is a different set of games. Keep its
  // page and sort separate from the original answer underneath.
  const [matchingView, changeMatches] = useState(defaultLog);
  const logView = preview ? matchingView : sharedView;
  const values = games?.map((g) => gameValue(g, metric));
  const available =
    !!values?.length &&
    games?.length === row.sample.performances &&
    values.every((v) => typeof v === "number") &&
    ["pts", "ast", "reb", "fg3m", "stl", "blk", "tov", "minutes"].includes(
      metric,
    );
  const matches = useMemo(
    () =>
      games?.filter((g) => {
        const v = gameValue(g, metric);
        return typeof v === "number" && v >= threshold;
      }),
    [games, metric, threshold],
  );
  const shown = preview ? matches : (games ?? partial);
  const loading = source.pending.includes(logKey);
  const collect = () => source.expand(item, false, true);
  useLayoutEffect(() => {
    const el = modal.current!;
    el.showModal();
    function restore() {
      if (!history.state?.nbaPerson) {
        close();
        const next = pending.current;
        if (next) requestAnimationFrame(() => next());
      } else {
        if (!history.state.full) {
          stop();
          share(false);
        }
        expand(!!history.state.full);
      }
    }
    window.addEventListener("popstate", restore);
    return () => {
      el.close();
      window.removeEventListener("popstate", restore);
    };
  }, [close, stop]);
  function leave(run: () => void) {
    pending.current = run;
    history.go(full ? -2 : -1);
  }
  function promote() {
    const steps = q.steps.slice();
    if (preview && available)
      steps.push({ stat: metric as Metric, min_value: threshold });
    const venue = logView.venue;
    if (venue === "home" || venue === "away" || venue === "neutral")
      steps.push({ venue });
    const request: GameRequest = {
      ...q,
      steps,
      rank: null,
      limit: null,
      include_ties: undefined,
      ...(row.player_id
        ? { player_ids: [row.player_id] }
        : { team_ids: [row.team_id!] }),
      ...(q.analysis && {
        analysis: {
          ...q.analysis,
          rank_by: undefined,
          within: [],
          top: undefined,
        },
      }),
    };
    leave(() => openSearch(request));
  }
  const progress = !games && (!partial || logError || loading) && (
    <LogProgress
      item={item}
      source={source}
      refresh={() => leave(refresh)}
      resume={sharing ? () => start(source, item) : undefined}
      stop={sharing ? stopShare : undefined}
    />
  );
  const context = view === "Overview" || view === "Game log";
  function tab(k: string) {
    change(k);
    hide(false);
    stopShare();
  }
  return (
    <dialog
      className={"gameBox person" + (full ? " full" : "")}
      style={{ "--ink": accent(club(row)) } as CSSProperties}
      ref={modal}
      aria-label={name(row)}
      onCancel={(e) => {
        e.preventDefault();
        history.back();
      }}
    >
      <div className="profileNav">
        <button onClick={() => (full ? leave(() => {}) : history.back())}>
          <Icon name="back" size={16} /> Back to results
        </button>
        {full ? (
          <button onClick={() => history.back()}>Back to panel</button>
        ) : (
          <button
            onClick={() => {
              history.pushState({ ...history.state, full: true }, "");
              expand(true);
              hide(false);
              modal.current?.scrollTo?.(0, 0);
            }}
          >
            {" "}
            <Icon name="expand" size={16} /> Full view
          </button>
        )}
      </div>
      <div className="profileBody">
        <div className="profileSummary">
          <PlayerHeading item={item} cols={cols} total={total} />
          <CoverageNote result={result} />
          {full && available && games && (
            <PlayerRecap item={item} games={games} metric={metric} />
          )}
        </div>
        <div className="profileDetail">
          <nav aria-label="Research view">
            {["Overview", "Game log", "Stats", "Compare"].map((k) => (
              <button aria-pressed={view === k} key={k} onClick={() => tab(k)}>
                {k}
              </button>
            ))}
          </nav>
          {context && available && (
            <div className="profileFilter">
              {view === "Overview" && (
                <PlayerBars
                  games={games!}
                  metric={metric}
                  threshold={threshold}
                  limit={limit}
                  full={full}
                  edit={() => setCustom(!custom)}
                  count={matches!.length}
                  result={result}
                />
              )}
              {(full || custom || preview || view === "Game log") && (
                <div className="threshold">
                  <button
                    type="button"
                    className="thresholdEdit"
                    aria-expanded={custom}
                    onClick={() => setCustom(!custom)}
                  >
                    {threshold}+ {gameLabel(metric)}{" "}
                    <Icon name="edit" size={14} />
                  </button>
                  <button
                    type="button"
                    className="passOnly"
                    aria-pressed={preview}
                    onClick={() => {
                      if (!preview) changeMatches({ ...sharedView, offset: 0 });
                      filter(!preview);
                      hide(false);
                      share(false);
                    }}
                  >
                    {preview ? "Show original sample" : "Show matching games"}
                    {view === "Game log" ? " · " + matches!.length : ""}
                  </button>
                </div>
              )}
              {custom && (
                <form
                  className="customThreshold"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setCustom(false);
                  }}
                >
                  <label>
                    At least{" "}
                    <input
                      autoFocus
                      aria-label="Threshold"
                      type="number"
                      required
                      min={0}
                      max={10000}
                      step="any"
                      value={threshold}
                      onChange={(e) => {
                        changeMatches((v) => ({ ...v, offset: 0 }));
                        limit(
                          Math.min(10000, Math.max(0, Number(e.target.value))),
                        );
                      }}
                    />{" "}
                    {gameLabel(metric)}
                  </label>
                  <button type="submit">Done</button>
                </form>
              )}
            </div>
          )}
          {view === "Stats" && (
            <PlayerStats
              item={item}
              cols={cols}
              games={games}
              metric={metric}
            />
          )}
          {view === "Compare" && (
            <section className="comparePeople">
              {incomplete && (
                <p role="status">
                  {error ? (
                    <>
                      {error}{" "}
                      <RetryButton
                        until={retryAt}
                        label="Resume"
                        onClick={more}
                      />
                    </>
                  ) : busy ? (
                    "Loading comparison choices…"
                  ) : (
                    <button type="button" className="morePeers" onClick={more}>
                      Include all {total} {row.player_id ? "players" : "teams"}
                    </button>
                  )}
                </p>
              )}
              {other ? (
                <label>
                  Compare with
                  <select
                    aria-label="Compare with"
                    value={peer ?? others[0].drill}
                    onChange={(e) => compare(Number(e.target.value))}
                  >
                    {others.map((x) => (
                      <option key={x.drill} value={x.drill}>
                        {x.label}
                        {x.row.rank ? " · #" + x.row.rank : ""}
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                !incomplete && (
                  <p>No other qualifying subject in this result.</p>
                )
              )}
              {other && (
                <PlayerComparison item={item} cols={cols} other={other} />
              )}
            </section>
          )}
          <div hidden={!context}>
            {preview && (
              <p>
                Showing games with at least {threshold} {gameLabel(metric)}. The
                original sample is unchanged.
              </p>
            )}
            {shown && (
              <>
                {hidden && (
                  <button onClick={() => hide(false)}>Show games</button>
                )}
                <div hidden={hidden}>
                  <GameLog
                    sourceLabel={item.label}
                    progress={progress}
                    columns={source.columns}
                    key={preview ? "matches" : "original"}
                    games={shown}
                    continuation={source.continuation(item)}
                    result={result}
                    overview={
                      view === "Overview" ? () => tab("Game log") : undefined
                    }
                    metric={metric}
                    view={logView}
                    onView={(v) =>
                      preview
                        ? changeMatches((old) => ({ ...old, ...v }))
                        : source.view(logKey, v)
                    }
                    hide={() => hide(true)}
                  />
                </div>
                {partial && !loading && !logError && (
                  <button type="button" onClick={collect}>
                    Analyze all {row.sample.performances} games
                  </button>
                )}
                {full && (
                  <div className="promote">
                    <button onClick={promote}>
                      Search this {row.player_id ? "player" : "team"}
                      {preview || logView.venue ? " with local filters" : ""}
                    </button>
                    {!preview && (
                      <button
                        onClick={() => {
                          if (!games) start(source, item);
                          share(true);
                        }}
                      >
                        Share game log
                      </button>
                    )}
                    <small>
                      The same qualifying rules apply. Back returns to these
                      results.
                    </small>
                  </div>
                )}
                {full && sharing && games && !preview && (
                  <article className="answerCard research">
                    <div className="hero">
                      <h4>
                        Game log · {seasonSpan(q)} {q.season_type}
                      </h4>
                      <h2>{name(row)}</h2>
                      <p>
                        {row.rank ? "#" + row.rank + " · " : ""}
                        {cols[0].show(row)} {cols[0].title} ·{" "}
                        {plural(games.length, "game")}
                      </p>
                      <small>
                        {describeScope(q, result.identities)} · Through{" "}
                        {result.cutoff}
                      </small>
                    </div>
                    <ShareGames
                      columns={source.columns}
                      item={item}
                      games={games}
                      view={logView}
                      wording={wording}
                      close={stopShare}
                    />
                  </article>
                )}
              </>
            )}
            {(!shown || hidden) && progress}
          </div>
        </div>
      </div>
    </dialog>
  );
}
