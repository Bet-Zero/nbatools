import LogProgress from "./LogProgress";
import type { GameLogs } from "./useGameLogs";
import { useEffect, useMemo, useRef, useState } from "react";
import type { SearchResult } from "../../api/study";
import type { Game, GameResult } from "../../api/search";
import { definitionText } from "../../lib/definitionText";
import { shareUrl } from "../../lib/answerLink";
import { download, report, tabular } from "../../lib/resultExport";
import { shownLog } from "../../lib/search";
import CopyButton from "../CopyButton";
import PageActions from "../PageActions";
import {
  gameCell,
  gameLabel,
  gameFields,
  logMetric,
  orderedGames,
  defaultLog,
  type LogView,
  type SampleRow,
} from "./logs";
import { panels, type ImageScope, type Grid } from "./image";

type Source = { data: SearchResult; grid: Grid; label: string };
type Logs = { samples: SampleRow[] } & (
  | { logOnly?: false; source: GameLogs; refresh: () => void }
  | { logOnly: true; games: Game[]; view: LogView; columns?: string[] }
);
type Props = Source & {
  result: SearchResult;
  english?: string;
  wording: string;
  logs?: Logs;
  close: () => void;
};
const formats = {
  csv: "text/csv",
  json: "application/json",
  txt: "text/plain",
};

function logSource(
  item: SampleRow,
  full: Game[],
  view: LogView = defaultLog,
  filtered = false,
  columns?: string[],
): Source {
  const games = orderedGames(full, filtered ? view : { ...view, venue: "" });
  const qualifier = filtered
    ? " · " + view.venue + " only (" + games.length + " of " + full.length + ")"
    : "";
  const sorted =
    " · " + view.sort.toUpperCase() + (view.asc ? " ascending" : " descending");
  const metric = logMetric(item.result);
  const stats = gameFields(item.result, metric, columns, view.sort);
  const data: GameResult = {
    ...item.result,
    counterpart: undefined,
    differences: undefined,
    comparison: undefined,
    drill: item.drill,
    rows: [
      {
        ...item.row,
        game_ids: games.map((g) => g.game_id),
        answer_value:
          typeof item.row.value === "number" ? item.row.value : null,
        value: games,
      },
    ],
    offset: 0,
    has_more: false,
  };
  const grid: Grid = {
    columns: [
      { name: "Date", fixed: true },
      { name: "Opponent", fixed: true },
      { name: "Result", fixed: true },
      ...stats.map((k) => ({
        name: gameLabel(k),
        metric: k,
        featured: k === metric,
      })),
    ],
    rows: games.map((g) => [
      g.game_date,
      (g.venue === "away" ? "@ " : "vs ") + g.opponent_team_abbr,
      g.wl + " " + (g.stats?.team_pts ?? "—") + "–" + (g.stats?.opp_pts ?? "—"),
      ...stats.map((k) => gameCell(g, k)),
    ]),
  };
  return { label: item.label + " · Game log" + qualifier + sorted, data, grid };
}

function subset(data: SearchResult, from: number, to: number): SearchResult {
  if ("view" in data)
    return data.support
      ? {
          ...data,
          support: {
            ...data.support,
            records: data.support.records.slice(from, to),
          },
        }
      : { ...data, rows: data.rows.slice(from, to) };
  const log = shownLog(data);
  return {
    ...data,
    counterpart: undefined,
    ...(!log &&
      to - from !== data.rows.length && {
        comparison: undefined,
        differences: undefined,
      }),
    rows: log
      ? [
          {
            ...log.group,
            game_ids: log.games.slice(from, to).map((g) => g.game_id),
            value: log.games.slice(from, to),
          },
        ]
      : data.rows.slice(from, to),
  };
}

function Preview({
  grid,
  scope,
  context,
}: {
  grid: Grid;
  scope: ImageScope;
  context: string[];
}) {
  const ref = useRef<HTMLDivElement>(null);
  const groups = useMemo(() => panels(grid, scope), [grid, scope]);
  const [at, select] = useState(0);
  const [file, set] = useState<{ url: string; data: File }>();
  const [error, fail] = useState("");
  const [attempt, retry] = useState(0);
  const page = groups[at];
  // One bounded image at a time, even if the table contains hundreds of panels.
  useEffect(() => {
    const card = ref.current?.closest<HTMLElement>(".answerCard");
    if (!card || !page) return;
    let active = true,
      url = "";
    const timer = window.setTimeout(() => {
      import("./snapshot")
        .then(({ snapshot }) =>
          snapshot(card, page, scope, context, at + 1, groups.length),
        )
        .then((data) => {
          if (!active) return;
          url = URL.createObjectURL(data);
          set({ data, url });
        })
        .catch(() => {
          if (active)
            fail(
              "Image unavailable here. Try fewer columns or download the data.",
            );
        });
    }, 140);
    return () => {
      active = false;
      clearTimeout(timer);
      if (url) URL.revokeObjectURL(url);
    };
  }, [at, page, groups.length, scope, context, attempt]);
  function move(i: number) {
    set(undefined);
    fail("");
    select(i);
    retry((a) => a + 1);
  }
  const payload = file && { files: [file.data] };
  let native = false;
  try {
    native = !!payload && !!navigator.share && !!navigator.canShare?.(payload);
  } catch {
    /* Unsupported file type. */
  }
  return (
    <div ref={ref} className="preview">
      <div className="spread">
        <button
          aria-label="Previous panel"
          disabled={!at}
          onClick={() => move(at - 1)}
        >
          ‹
        </button>
        <small>
          Panel {at + 1} of {groups.length}
        </small>
        <button
          aria-label="Next panel"
          disabled={at + 1 >= groups.length}
          onClick={() => move(at + 1)}
        >
          ›
        </button>
      </div>
      {file ? (
        <>
          <img alt={scope + " preview " + (at + 1)} src={file.url} />
          <a href={file.url} download={file.data.name}>
            Save image {at + 1}
          </a>
          {native && (
            <button
              onClick={async () => {
                try {
                  await navigator.share(payload);
                } catch (e) {
                  if (!(e instanceof DOMException && e.name === "AbortError"))
                    fail("Share unavailable. Save the image instead.");
                }
              }}
            >
              Share image
            </button>
          )}
        </>
      ) : !error ? (
        <p role="status">Preparing preview…</p>
      ) : null}
      {error && (
        <div role="alert">
          {error} <button onClick={() => move(at)}>Retry</button>
        </div>
      )}
    </div>
  );
}

function Selection({
  data,
  grid,
  label,
  wording,
}: { wording: string } & Source) {
  const n = grid.rows.length;
  const [scope, choose] = useState<ImageScope>("Both");
  const [start, first] = useState(1),
    [end, last] = useState(n);
  const [hidden, hide] = useState<number[]>([]);
  const columns = grid.columns.filter((_, i) => !hidden.includes(i));
  const rows = grid.rows
    .slice(start - 1, end)
    .map((row) => row.filter((_, i) => !hidden.includes(i)));
  const valid =
    Number.isInteger(start) &&
    Number.isInteger(end) &&
    start > 0 &&
    end >= start &&
    end <= n;
  const range =
    start === 1 && end === n
      ? "All " + n + " rows"
      : "Selected rows " + start + "–" + end + " of " + n;
  const description = label + " · " + range;
  const selected = subset(data, start - 1, end);
  const context = Array.from(
    new Set([
      wording,
      scope === "Card" ? "" : description,
      "Through " + data.cutoff,
      ...data.notes.filter((n) => n !== "Regular season by default."),
      data.complete === false ? "Partial coverage" : "",
      "view" in data
        ? data.support?.scope
        : data.excluded &&
            !data.notes.some((n) =>
              n.startsWith("Excluded " + data.excluded + " "),
            )
          ? data.excluded + " excluded"
          : "",
      !("view" in data) ? data.population_note : "",
    ]),
  ).filter((line): line is string => Boolean(line));
  const key = JSON.stringify([scope, context, columns, rows]);
  return (
    <>
      <div className="spread">
        {(["Card", "Table", "Both"] as const).map((s) => (
          <button key={s} aria-pressed={scope === s} onClick={() => choose(s)}>
            {s}
          </button>
        ))}
      </div>
      <details>
        <summary>Choose rows and columns</summary>
        <div className="spread">
          <label>
            From
            <input
              type="number"
              min="1"
              max={n}
              value={start || ""}
              onChange={(e) => first(Number(e.target.value))}
            />
          </label>
          <label>
            To
            <input
              type="number"
              min={start}
              max={n}
              value={end || ""}
              onChange={(e) => last(Number(e.target.value))}
            />
          </label>
        </div>
        <small>Image and clipboard columns</small>
        <div className="checks">
          {grid.columns.map(
            (c, i) =>
              !c.fixed && (
                <label key={i}>
                  <input
                    type="checkbox"
                    checked={!hidden.includes(i)}
                    onChange={() =>
                      hide(
                        hidden.includes(i)
                          ? hidden.filter((x) => x !== i)
                          : [...hidden, i],
                      )
                    }
                  />
                  {c.name}
                </label>
              ),
          )}
        </div>
        <button
          onClick={() => {
            first(1);
            last(n);
            hide([]);
          }}
        >
          Reset selection
        </button>
      </details>
      {valid ? (
        <>
          <strong>{description}</strong>
          <Preview
            key={key}
            grid={{ columns, rows }}
            context={context}
            scope={scope}
          />
          <small>
            Data files retain every field and full-sample statistics for the
            chosen rows. The card keeps the original answer.
          </small>
          <div className="spread">
            {(Object.keys(formats) as (keyof typeof formats)[]).map((ext) => (
              <button
                key={ext}
                aria-label={"Save " + ext.toUpperCase()}
                onClick={() =>
                  download(
                    report(selected, ext, description),
                    "NBA-Tools-" +
                      data.cutoff +
                      "-" +
                      rows.length +
                      "-rows." +
                      ext,
                    formats[ext],
                  )
                }
              >
                {ext === "txt" ? "Text" : ext.toUpperCase()}
              </button>
            ))}
          </div>
          <CopyButton
            label="Copy table"
            text={() =>
              tabular(
                columns.map((c) => c.name),
                rows,
              )
            }
          />
          <CopyButton
            label="Copy text"
            text={() => report(selected, "txt", description)}
          />
        </>
      ) : (
        <p role="alert">Choose a range within 1–{n}.</p>
      )}
    </>
  );
}

export function ShareGames({
  columns,
  item,
  games,
  view,
  close,
  wording,
}: {
  item: SampleRow;
  columns?: string[];
  games: Game[];
  view: LogView;
  close: () => void;
  wording: string;
}) {
  return (
    <Share
      result={item.result}
      wording={wording}
      close={close}
      {...logSource(item, games, view, false, columns)}
      logs={{
        samples: [item],
        games,
        view,
        logOnly: true,
        columns,
      }}
    />
  );
}

export default function Share({
  result,
  english,
  wording,
  logs,
  close,
  ...source
}: Props) {
  const [index, choose] = useState(logs?.logOnly ? 0 : -1);
  const [filtered, filter] = useState(false);
  const sample = logs?.samples[index],
    loaded = logs?.logOnly
      ? logs
      : sample && logs?.source.logs[sample.key ?? sample.label];
  const link = shareUrl(result);
  const chosen =
    sample && loaded?.games
      ? logSource(
          sample,
          loaded.games,
          loaded.view,
          filtered,
          logs?.logOnly ? logs.columns : logs?.source.columns,
        )
      : source;
  return (
    <section className="share subpanel" aria-label="Share answer">
      <div className="spread">
        <h3>Share answer</h3>
        <button onClick={close}>Close</button>
      </div>
      {logs && !logs.logOnly && (
        <label>
          Include
          <select
            value={index}
            onChange={(e) => {
              const i = Number(e.target.value);
              choose(i);
              filter(false);
              if (i >= 0) logs.source.expand(logs.samples[i], false, true);
            }}
          >
            <option value={-1}>{source.label}</option>
            {logs.samples.map((x, i) => (
              <option key={i} value={i}>
                {x.label} · Game log
              </option>
            ))}
          </select>
        </label>
      )}
      {loaded?.view?.venue && (
        <label>
          <input
            type="checkbox"
            checked={filtered}
            onChange={(e) => filter(e.target.checked)}
          />
          Only {loaded.view.venue} games (local filter)
        </label>
      )}
      {sample && logs && !logs.logOnly && !loaded?.games ? (
        <LogProgress
          item={sample}
          source={logs.source}
          refresh={logs.refresh}
        />
      ) : (
        <Selection
          key={String(index) + chosen.label}
          {...chosen}
          wording={wording}
        />
      )}
      <hr />
      {english ? (
        <CopyButton label="Copy search" text={english} />
      ) : (
        <CopyButton label="Copy summary" text={wording} />
      )}
      <CopyButton
        label="Copy definition"
        text={definitionText(result.request)}
      />
      {link ? (
        <CopyButton label="Copy answer link" text={link} />
      ) : (
        <small>Link unavailable for this definition.</small>
      )}
      <small>
        A link reopens the original search. It requires access to this site and
        data version. Local links only work on this device. Send a file to keep
        this view.
      </small>
      <details>
        <summary>Original page</summary>
        <PageActions result={result} />
      </details>
    </section>
  );
}
