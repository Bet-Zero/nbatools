import Art from "./Art";
import { rowArt } from "./artwork";
import LogProgress from "./LogProgress";
import WideTable from "./WideTable";
import RetryButton from "../RetryButton";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { GameRequest, Metric } from "../../api/search";
import { describeScope, seasonSpan } from "../../lib/search";
import { plural } from "../../lib/resultDisplay";
import type useGameLogs from "./useGameLogs";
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
  close: () => void;
  more: () => void;
  busy: boolean;
  error: string;
  retryAt?: number;
  incomplete: boolean;
  openSearch: (q: GameRequest) => void;
  refresh: () => void;
  wording: string;
  source: ReturnType<typeof useGameLogs>;
};
export default function Person({
  item,
  cols,
  peers,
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
}: Props) {
  const { row, result, label } = item;
  const logKey = item.key ?? label;
  const q = result.request;
  const [full, expand] = useState(false),
    [view, change] = useState("Overview");
  const [peer, compare] = useState<number>();
  const others = peers.filter((x) => x.drill !== item.drill);
  const other = (others.find((x) => x.drill === peer) ?? others[0])?.row;
  const modal = useRef<HTMLDialogElement>(null);
  const pending = useRef<() => void>(undefined);
  const [preview, filter] = useState(false);
  const [sharing, share] = useState(false);
  const [hidden, hide] = useState(false);
  const metric = logMetric(result);
  const [threshold, limit] = useState(metric === "pts" ? 20 : 5);
  const { games, view: logView = defaultLog } = source.logs[logKey] ?? {};
  const values = games?.map((g) => gameValue(g, metric));
  const available =
    !!values?.length &&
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
  const shown = preview ? matches : games;
  useLayoutEffect(() => {
    const el = modal.current!;
    el.showModal();
    function restore() {
      if (!history.state?.nbaPerson) {
        close();
        const next = pending.current;
        if (next) requestAnimationFrame(() => next());
      } else expand(!!history.state.full);
    }
    window.addEventListener("popstate", restore);
    return () => {
      el.close();
      window.removeEventListener("popstate", restore);
    };
  }, [close]);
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
  const context = view === "Overview" || view === "Game log";
  return (
    <dialog
      className={"gameBox person" + (full ? " full" : "")}
      ref={modal}
      aria-label={name(row)}
      onCancel={(e) => {
        e.preventDefault();
        history.back();
      }}
    >
      <div className="spread">
        <button onClick={() => history.back()}>
          ‹ {full ? "Back to panel" : "Back to results"}
        </button>
        {!full && (
          <button
            onClick={() => {
              history.pushState({ ...history.state, full: true }, "");
              expand(true);
              hide(false);
            }}
          >
            Full view ↗
          </button>
        )}
      </div>
      <small>{wording}</small>
      <h2>
        <Art
          {...rowArt(row, q)}
          compact
          kind={row.player_id ? "thumbnail" : "mark"}
        />{" "}
        {name(row)}
      </h2>
      <p>
        {row.rank &&
          "#" + row.rank + ((row.tied ?? 0) > 1 ? " (tie)" : "") + " · "}
        {plural(row.sample.performances, "game")} · {cols[0].show(row)}{" "}
        {cols[0].title}
      </p>
      {full && (
        <nav aria-label="Research view">
          {["Overview", "Game log", "Stats", "Compare"].map((k) => (
            <button
              aria-pressed={view === k}
              key={k}
              onClick={() => {
                change(k);
                hide(false);
                if (k === "Compare" && incomplete && !busy && !error) more();
              }}
            >
              {k}
            </button>
          ))}
        </nav>
      )}
      {(!full || context) && available && (
        <div className="threshold">
          <label>
            <input
              aria-label="Threshold"
              type="number"
              min={0}
              max={10000}
              step="any"
              value={threshold}
              onChange={(e) => limit(Math.max(0, Number(e.target.value)))}
            />
            + {gameLabel(metric)} · {matches!.length} of {values!.length} games
          </label>
          <button
            aria-pressed={preview}
            onClick={() => {
              filter(!preview);
              hide(false);
            }}
          >
            {preview ? "Show original sample" : "Show matching games"}
          </button>
        </div>
      )}
      {full && (view === "Stats" || view === "Compare") && (
        <>
          {view === "Compare" && (
            <>
              {incomplete && (
                <p role="status">
                  {error || "Loading comparison choices…"}{" "}
                  {error && (
                    <RetryButton
                      until={retryAt}
                      label="Resume"
                      onClick={more}
                    />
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
            </>
          )}
          <WideTable owner={row} label="statistics">
            <table>
              <thead>
                <tr>
                  <th>Measure</th>
                  <th>{name(row)}</th>
                  {view === "Compare" && other && <th>{name(other)}</th>}
                </tr>
              </thead>
              <tbody>
                {!cols.some((c) => c.title === "GP") && (
                  <tr>
                    <th>GP</th>
                    <td>{row.sample.performances}</td>
                    {view === "Compare" && other && (
                      <td>{other.sample.performances}</td>
                    )}
                  </tr>
                )}
                {cols.map((k) => (
                  <tr key={k.key}>
                    <th>{k.title}</th>
                    <td>{k.show(row)}</td>
                    {view === "Compare" && other && <td>{k.show(other)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </WideTable>
        </>
      )}
      <div hidden={full && !context}>
        {preview && (
          <p>
            Showing games with at least {threshold} {gameLabel(metric)}. The
            original sample is unchanged.
          </p>
        )}
        {shown ? (
          <>
            {hidden && <button onClick={() => hide(false)}>Show games</button>}
            <div hidden={hidden}>
              <GameLog
                columns={source.columns}
                key={preview ? "matches" : "original"}
                games={shown}
                result={result}
                metric={metric}
                view={logView}
                onView={(v) => source.view(logKey, v)}
                hide={() => hide(true)}
              />
            </div>
            {full && (
              <div className="promote">
                <button onClick={promote}>
                  Search this {row.player_id ? "player" : "team"}
                  {preview || logView.venue ? " with local filters" : ""}
                </button>
                {!preview && (
                  <button onClick={() => share(true)}>Share game log</button>
                )}
                <small>
                  Starting a search reapplies the original qualifications to
                  this subject. Your board stays available with Back.
                </small>
              </div>
            )}
            {full && sharing && games && !preview && (
              <article className="answerCard research">
                <div className="hero">
                  <h4>
                    Game log · {seasonSpan(q)} {q.season_type}
                  </h4>
                  <h2>
                    <Art
                      {...rowArt(row, q)}
                      compact
                      kind={row.player_id ? "thumbnail" : "mark"}
                    />{" "}
                    {name(row)}
                  </h2>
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
                  close={() => share(false)}
                />
              </article>
            )}
          </>
        ) : (
          <LogProgress
            item={item}
            source={source}
            refresh={() => leave(refresh)}
          />
        )}
      </div>
    </dialog>
  );
}
