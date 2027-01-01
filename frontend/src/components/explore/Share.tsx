import { annotation, tagged, combineNotes, fileNotes } from "../../api/notes";
import { fileReadings, sameAnswer } from "./answerTable";
import type { Answer } from "./answer";
import { besideCutoff, sourceCutoff } from "../../lib/studyGames";
import type { PlotSource } from "./useSampleEvidence";
import { logSource, seriesFile } from "./logSource";
import { cutoffLabel } from "./gameScope";
import { displayNote, routineNote, turnoverDefinition } from "./answerNotes";
import { pairedBox, outcomeStreak } from "../../lib/gameOrder";
import { attendanceRange } from "../../lib/studyDisplay";
import { shootingRank } from "../../lib/shooting";
import type { SplitPlan } from "./presentation";
import { Sheet, Segments } from "./Controls";
import Icon from "./Icon";
import "./share.css";
import { useCoverage } from "../../hooks/coverage";
import { useArtwork } from "../../lib/artwork";
import LogProgress from "./LogProgress";
import { useLogConsumer, type GameLogs } from "./useGameLogs";
import { useEffect, useMemo, useRef, useState } from "react";
import type { SearchResult } from "../../api/study";
import type { Game } from "../../api/search";
import { definitionText } from "../../lib/definitionText";
import { shareUrl } from "../../lib/answerLink";
import { download, report, tabular } from "../../lib/resultExport";
import { countData, exportSelection } from "../../lib/collection";
import type { useCollection } from "./collection";
import RetryButton from "../RetryButton";
import CopyButton from "../CopyButton";
import PageActions from "../PageActions";
import { defaultLog, type LogView, type SampleRow } from "./logs";
import { evidenceKey, panels, type ImageScope, type Grid } from "./image";

type Source = {
  facts?: Answer;
  data: SearchResult;
  shooting?: Pick<
    NonNullable<ReturnType<typeof shootingRank>>,
    "absence" | "minimum"
  > | null;
  grid: Grid;
  label: string;
  /** Literal status notes already explained by the structured table heading. */
  captionNotes?: string[];
  /** Card already has the scope and notes. Tables and logs stand alone. */
  selfContainedCard?: boolean;
  split?: Pick<
    SplitPlan,
    | "rows"
    | "standalone"
    | "context"
    | "competition"
    | "label"
    | "notes"
    | "contextNotes"
  >;
};
type Logs =
  | { series: PlotSource[]; logOnly?: false }
  | ({ samples: SampleRow[] } & (
      | { logOnly?: false; source: GameLogs; refresh: () => void }
      | { logOnly: true; games: Game[]; view: LogView; columns?: string[] }
    ));
type Collection = Pick<
  ReturnType<typeof useCollection>,
  "data" | "error" | "retryAt" | "changed" | "collectingAll" | "more" | "pause"
>;
type Props = Source & {
  collection?: Collection;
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
  // Selection keys this component on all image inputs. Keep one stable
  // specification when an unrelated parent rerenders during capture.
  const [input] = useState(() => ({ grid, context }));
  const groups = useMemo(() => panels(input.grid, scope), [input, scope]);
  const [zoom, enlarge] = useState(false);
  const [at, select] = useState(0);
  const artwork = useArtwork();
  const [rendered, set] = useState<{
    url: string;
    data: File;
    artwork: typeof artwork;
  }>();
  // A refreshed grant invalidates the previous downloadable file immediately.
  const file = rendered?.artwork === artwork ? rendered : undefined;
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
          snapshot(card, page, scope, input.context, at + 1, groups.length),
        )
        .then((data) => {
          if (!active) return;
          url = URL.createObjectURL(data);
          set({ data, url, artwork });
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
  }, [at, page, groups.length, scope, input, attempt, artwork]);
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
      {groups.length > 1 && (
        <div className="panelPosition">
          <button
            type="button"
            aria-label="Previous panel"
            disabled={!at}
            onClick={() => move(at - 1)}
          >
            <Icon name="back" />
          </button>
          <small aria-live="polite">
            Image {at + 1} of {groups.length}
          </small>
          <button
            type="button"
            aria-label="Next panel"
            disabled={at + 1 >= groups.length}
            onClick={() => move(at + 1)}
          >
            <Icon name="forward" />
          </button>
        </div>
      )}
      {file ? (
        <>
          <button
            type="button"
            className="imageProof"
            aria-label="Enlarge preview"
            onClick={() => enlarge(true)}
          >
            <img alt={scope + " preview " + (at + 1)} src={file.url} />
          </button>
          {zoom && (
            <Sheet
              title="Image preview"
              action="Close"
              close={() => enlarge(false)}
              className="largeProof"
            >
              <div className="sheetBody">
                <img alt={scope + " enlarged " + (at + 1)} src={file.url} />
              </div>
            </Sheet>
          )}
          <div className="imagePrimary">
            <a
              className="primaryAction"
              href={file.url}
              download={file.data.name}
            >
              <Icon name="download" size={18} /> Save image
              {groups.length > 1 ? " " + (at + 1) : ""}
            </a>
            {native && (
              <button
                className="shareNative"
                type="button"
                onClick={async () => {
                  try {
                    await navigator.share(payload);
                  } catch (e) {
                    if (!(e instanceof DOMException && e.name === "AbortError"))
                      fail(
                        "Sharing is unavailable. You can still save the image.",
                      );
                  }
                }}
              >
                <Icon name="share" size={18} /> Share image
              </button>
            )}
          </div>
        </>
      ) : !error ? (
        <p role="status" className="preparingImage">
          Preparing preview…
        </p>
      ) : null}
      {error && (
        <div role="alert">
          {error} <button onClick={() => move(at)}>Retry</button>
        </div>
      )}
    </div>
  );
}

function TableProgress({
  collection,
  back,
}: {
  collection: Collection;
  back: () => void;
}) {
  const { data, error, retryAt, changed, more } = collection;
  const { count, total } = countData(data);
  return (
    <div
      className="preparingImage collectionStatus"
      role={error && !retryAt ? "alert" : "status"}
    >
      <span>
        {error && !changed && `${data.offset ? 0 : count} of ${total} rows · `}
        {error || `Gathering rows · ${data.offset ? 0 : count} of ${total}`}
      </span>
      {error && !changed && (
        <RetryButton until={retryAt} label="Resume" onClick={() => more()} />
      )}
      <button type="button" onClick={back}>
        {error ? "Back to card" : "Cancel"}
      </button>
    </div>
  );
}

type SelectionState = { start?: number; end?: number; hidden?: number[] };
function Selection({
  selection,
  update,
  data,
  facts,
  grid,
  label,
  wording,
  captionNotes,
  selfContainedCard,
  shooting: rule,
  split,
  include,
  collection,
  links,
  files,
  scope,
  choose,
}: {
  selection: SelectionState;
  update: (patch: SelectionState) => void;
  wording: string;
  collection?: Collection;
  include: React.ReactNode;
  links: React.ReactNode;
  files: React.ReactNode;
  scope: ImageScope;
  choose: (s: ImageScope) => void;
} & Source) {
  const n = grid.rows.length;

  const { hidden = [] } = selection;
  const start = grid.comparison ? 1 : (selection.start ?? 1);
  const end = grid.comparison ? n : (selection.end ?? n);
  const first = (start: number) => update({ start });
  const last = (end?: number) => update({ end });
  const hide = (hidden: number[]) => update({ hidden });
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
  const range = grid.comparison
    ? "2 samples"
    : start === 1 && end === n
      ? n === 1
        ? "1 row"
        : !("view" in data) &&
            data.request.limit &&
            !data.request.rank &&
            data.request.limit < data.group_count &&
            data.drill == null &&
            n === data.request.limit
          ? n + " displayed rows"
          : "All " + n + " rows"
      : start === end
        ? "Selected row " + start + " of " + n
        : "Selected rows " + start + "–" + end + " of " + n;
  const emptyScope = data === facts?.source && facts.tally?.emptyScope;
  const description = emptyScope || label + " · " + range;
  const warning = useCoverage(data);
  const includedContext =
    split && end > n - split.context.length ? split.contextNotes : [];
  // Keep original notes in data files. A selected subset owns only its
  // samples' notes, including a caveat shared by both sides.
  const noteSource =
    split && (start !== 1 || end !== n)
      ? {
          ...data,
          ...combineNotes(
            ...split.rows.slice(start - 1, end).map((x) => x.result),
          ),
        }
      : data;
  const contextOnly = split?.context.length && start > n - split.context.length;
  const visibleNotes =
    split && !contextOnly
      ? [...split.notes, ...includedContext]
      : noteSource.notes;
  const selected = exportSelection(
    warning ? { ...noteSource, ...fileNotes(noteSource, warning) } : noteSource,
    start - 1,
    grid.comparison ? 1 : end,
  );
  const splitCard = split && scope !== "Table";
  const ranking = facts && sameAnswer(data, facts) ? facts.ranking : undefined;
  const field =
    ranking && "tableScope" in ranking ? ranking.tableScope : undefined;
  const tableTitle =
    (contextOnly ? "Comparison for " : "") +
    (split?.standalone ?? field ?? wording);
  const hasScope = scope !== "Table" && selfContainedCard;
  const shooting =
    scope === "Table" && (rule === undefined ? shootingRank(data) : rule);
  const qualification = shooting && (shooting.absence || shooting.minimum);
  const normalized = (s: string) =>
    s.replace(/\bmin(?:imum)?\.?\s/gi, "min ").toLowerCase();
  // Keep the reason and range on a standalone table. A partial attendance
  // card already shows them, including its player and filter wording.
  const interval = "view" in data && attendanceRange(data);
  const notes = visibleNotes.filter(
    (note) =>
      !(
        tagged(noteSource, note, "pregame") &&
        !("view" in data) &&
        data.request.period &&
        !data.request.steps.length &&
        (data.request.calculation === "games" ||
          (Array.isArray(data.request.group_by) &&
            data.request.group_by.includes("game")))
      ) &&
      (!routineNote(note, noteSource) ||
        tagged(noteSource, note, "team_turnovers")) &&
      !(
        !("view" in data) &&
        (pairedBox(data) ||
          outcomeStreak(data) ||
          (data.request.calculation === "record" &&
            !data.request.analysis &&
            data.request.steps.every(
              (s) =>
                "venue" in s ||
                "wl" in s ||
                ("player_id" in s && !s.conditions?.length),
            ))) &&
        turnoverDefinition(noteSource, note)
      ) &&
      !(interval && tagged(noteSource, note, "unresolved_stage")),
  );
  const caption = besideCutoff(data);
  const context = Array.from(
    new Set([
      splitCard || hasScope ? "" : (caption?.(tableTitle) ?? tableTitle),
      qualification &&
        !normalized(tableTitle).includes(normalized(qualification)) &&
        qualification,
      scope === "Card" ||
      (emptyScope && hasScope) ||
      (splitCard && start === 1 && end === n)
        ? ""
        : description,
      scope !== "Card" && evidenceKey(columns, rows),
      warning,
      interval &&
        scope === "Table" &&
        `Missed-game rate ${interval}. Roster dates or appearances remain unresolved.`,
      ...(hasScope
        ? scope === "Both"
          ? includedContext
          : []
        : notes.map((n) => displayNote(n, noteSource))),
      data.complete === false ? "Partial coverage" : "",
      "view" in data
        ? data.support?.scope
        : data.excluded &&
            !noteSource.notes.some(
              (n) =>
                annotation(noteSource, n)?.count === data.excluded &&
                annotation(noteSource, n)?.code.startsWith("excluded_"),
            )
          ? data.excluded + " excluded"
          : "",
      !("view" in data) ? data.population_note : "",
    ]),
  ).filter(
    (line): line is string =>
      Boolean(line) &&
      !(scope === "Table" && line && captionNotes?.includes(line)),
  );
  const key = JSON.stringify([
    scope,
    context,
    columns,
    rows,
    grid.art?.slice(start - 1, end),
  ]);
  const answer = useRef<HTMLDivElement>(null);
  function copyAnswer() {
    const card = answer.current?.closest(".answerCard");
    const text = Array.from(card?.children ?? [])
      .filter(
        (node) =>
          node instanceof HTMLElement &&
          node.matches(
            ".hero, p, .compareRows, .differences, [data-card-content]",
          ),
      )
      .map((node) =>
        (node as HTMLElement).innerText.replace(/\s+/g, " ").trim(),
      );
    if (split && !text.some((s) => s.includes(split.competition)))
      text.push(split.competition);
    return [
      ...new Set([
        ...text,
        cutoffLabel(data),
        ...context.filter((line) => !text.includes(line)),
      ]),
    ]
      .filter(Boolean)
      .join("\n");
  }
  function save(ext: keyof typeof formats) {
    download(
      report(selected, ext, description, fileReadings(selected, facts)),
      "NBA-Tools-" +
        sourceCutoff(data) +
        "-" +
        (emptyScope
          ? "zero-count."
          : grid.comparison
            ? "1-comparison."
            : rows.length + "-rows.") +
        ext,
      formats[ext],
    );
  }
  const subset = start !== 1 || end !== n;
  return (
    <div ref={answer}>
      <Segments
        label="Image contents"
        hideLabel
        choices={[
          ["Card", "Card"],
          ["Table", "Table"],
          ["Both", "Both"],
        ]}
        value={scope}
        onPick={choose}
      />
      {include}
      {split && split.context.length > 0 && scope !== "Card" && (
        <label className="limitScope">
          <input
            type="checkbox"
            checked={end === n}
            onChange={(e) => {
              first(1);
              last(e.target.checked ? undefined : n - split.context.length);
            }}
          />
          Include {split.context[0].label.toLowerCase()} as a comparison
        </label>
      )}
      {collection && scope !== "Card" ? (
        <TableProgress collection={collection} back={() => choose("Card")} />
      ) : valid ? (
        <>
          {(subset || hidden.length > 0) && (
            <small className="shareScope">
              {range}
              {hidden.length > 0
                ? " · " + hidden.length + " hidden in the image"
                : ""}
              . The card keeps the full answer.
            </small>
          )}
          <Preview
            key={key}
            grid={{ columns, rows, art: grid.art?.slice(start - 1, end) }}
            context={context}
            scope={scope}
          />
          <div className="quickCopies">
            <CopyButton
              icon={<Icon name="copy" size={16} />}
              label="Copy answer"
              text={copyAnswer}
            />
            {scope !== "Card" && (
              <button
                type="button"
                aria-label="Save CSV"
                onClick={() => save("csv")}
              >
                <Icon name="download" size={16} />
                {subset ? "Selected CSV" : "Full CSV"}
              </button>
            )}
          </div>
        </>
      ) : (
        <p role="alert">Choose a range within 1–{n}.</p>
      )}
      <div className="searchCopy">{links}</div>
      <details className="exportDetails">
        <summary>More export options</summary>
        <div className="fileOptions">
          {collection ? (
            scope === "Card" && (
              <button type="button" onClick={() => choose("Table")}>
                Load all {countData(collection.data).total} rows for CSV, JSON
                and text
              </button>
            )
          ) : (
            <>
              <strong>{description}</strong>
              <details className="rangeOptions" hidden={!!emptyScope}>
                <summary>
                  {grid.comparison
                    ? "Choose columns"
                    : "Choose rows and columns"}
                </summary>
                {!grid.comparison && (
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
                )}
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
                    last();
                    hide([]);
                  }}
                >
                  Reset selection
                </button>
              </details>
              {valid && (
                <>
                  <small>
                    {emptyScope
                      ? "The files keep the zero count and the original empty result."
                      : grid.comparison
                        ? "Data files keep both samples and the calculation in one comparison row."
                        : "Data files keep all fields for the chosen rows and the original sample statistics. The card always shows the full answer."}
                  </small>
                  <div className="dataTypes">
                    {(Object.keys(formats) as (keyof typeof formats)[]).map(
                      (ext) => (
                        <button
                          key={ext}
                          aria-label={
                            ext === "csv" && scope !== "Card"
                              ? "Download CSV"
                              : "Save " + ext.toUpperCase()
                          }
                          type="button"
                          onClick={() => save(ext)}
                        >
                          {ext === "txt" ? "Text" : ext.toUpperCase()}
                        </button>
                      ),
                    )}
                  </div>
                  <div className="dataCopies">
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
                      text={() =>
                        report(
                          selected,
                          "txt",
                          description,
                          fileReadings(selected, facts),
                        )
                      }
                    />
                  </div>
                </>
              )}
            </>
          )}
          {files}
        </div>
      </details>
    </div>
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

/** Reuse the in-place log, including its ordering and pending request.
 * A preview may illustrate the card but must never become a "full" file. */
export function GameListShare({
  item,
  source,
  close,
  wording,
  english,
}: {
  item: SampleRow;
  source: GameLogs;
  close: () => void;
  wording: string;
  english?: string;
}) {
  const key = item.key ?? item.label;
  const log = source.logs[key];
  const file = useLogConsumer();
  const selection = logSource(
    item,
    log?.games ?? log?.partial ?? [],
    log?.view,
    false,
    source.columns,
  );
  const progress: Collection | undefined = log?.games
    ? undefined
    : {
        data: selection.data,
        collectingAll: false,
        error: source.stale
          ? "Data changed. Run the search again."
          : (log?.error ?? ""),
        changed: source.stale,
        retryAt: log?.retryAt,
        more: () => file.start(source, item),
        pause: file.stop,
      };
  return (
    <Share
      {...selection}
      collection={progress}
      logs={
        log?.games
          ? {
              logOnly: true,
              view: log.view ?? defaultLog,
              samples: [item],
              games: log.games,
              columns: source.columns,
            }
          : undefined
      }
      selfContainedCard
      result={item.result}
      close={close}
      english={english}
      wording={wording}
    />
  );
}

export default function Share({
  result,
  english,
  wording,
  logs: choices,
  close,
  collection,
  ...source
}: Props) {
  // Returning from a log must restore a deliberate subset, including after
  // a progressive load. An absent end follows the complete collection.
  const [selections, setSelections] = useState<Record<string, SelectionState>>(
    {},
  );
  const file = useLogConsumer();
  const logs = choices && !("series" in choices) ? choices : undefined;
  const series = choices && "series" in choices ? choices.series : undefined;
  const [index, choose] = useState(logs?.logOnly ? 0 : -1);
  const [filtered, filter] = useState(false);
  const plot = series?.[index];
  const sample = logs?.samples[logs.logOnly ? 0 : index],
    loaded = logs?.logOnly
      ? logs
      : sample && logs?.source.logs[sample.key ?? sample.label];
  const link = shareUrl(result);
  const chosen = plot
    ? seriesFile(plot, filtered)
    : sample && loaded?.games
      ? logSource(
          source.split
            ? { ...sample, label: source.split.label(sample) }
            : sample,
          loaded.games,
          loaded.view,
          filtered,
          logs?.logOnly ? logs.columns : logs?.source.columns,
        )
      : source;
  // A card needs only the current answer. Start paging when the user
  // explicitly requests the underlying table or a full data file.
  const slot = JSON.stringify([result.generation, index, chosen?.label]);
  const [scope, setScope] = useState<ImageScope>(collection ? "Card" : "Both");
  const startedHere = useRef(false);
  function pause() {
    if (collection && startedHere.current) collection.pause();
    startedHere.current = false;
  }
  function pick(next: ImageScope) {
    if (next === "Card") pause();
    else if (!plot && collection && scope === "Card") {
      // Upgrade a page in flight to the full log. A caller who started the
      // page elsewhere still owns cancellation of that request.
      startedHere.current = !collection.collectingAll;
      collection.more();
    }
    setScope(next);
  }
  const include = (
    <>
      {choices && !choices.logOnly && (
        <label className="includeScope">
          Include
          <select
            value={index}
            onChange={(e) => {
              const i = Number(e.target.value);
              if (i >= 0) pause();
              choose(i);
              filter(false);
              if (i >= 0 && series) file.startWith(series[i].collect);
              else if (i >= 0 && logs && !logs.logOnly)
                file.start(logs.source, logs.samples[i]);
              else file.stop();
            }}
          >
            <option value={-1}>
              {!source.split?.context.length &&
              source.label === "Split summary" &&
              logs?.samples.length === 2
                ? "Both splits"
                : source.label}
            </option>
            {series?.map((x, i) => (
              <option key={x.key} value={i}>
                {x.label} · Game log
              </option>
            ))}
            {logs?.samples.map((x, i) => (
              <option key={i} value={i}>
                {source.split?.label(x) ?? x.label} · Game log
              </option>
            ))}
          </select>
        </label>
      )}
      {(plot?.view?.venue || loaded?.view?.venue) && (
        <label className="limitScope">
          <input
            type="checkbox"
            checked={filtered}
            onChange={(e) => filter(e.target.checked)}
          />
          Only {plot?.view?.venue || loaded?.view?.venue} games (local filter)
        </label>
      )}
    </>
  );
  const links = (
    <>
      <CopyButton
        icon={<Icon name="copy" size={16} />}
        label="Copy search"
        text={english || definitionText(result.request)}
      />
      <small>
        Paste in NBA Tools to run the search again. Save the image to keep this
        result.
      </small>
    </>
  );
  const files = (
    <>
      {!english && <CopyButton label="Copy summary" text={wording} />}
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
        <PageActions result={result} facts={source.facts} />
      </details>
    </>
  );
  return (
    <Sheet
      title="Share answer"
      close={() => {
        pause();
        close();
      }}
      action="Close"
      className="shareSheet"
    >
      <div className="sheetBody">
        {plot && !plot.games ? (
          <>
            {include}
            {plot.progress(
              () => {
                file.stop();
                choose(-1);
                filter(false);
              },
              () => file.startWith(plot.collect),
            )}
          </>
        ) : !chosen ? (
          <>
            {include}
            <p role="alert">
              This game log couldn’t be verified. Run the question again.
            </p>
          </>
        ) : sample && logs && !logs.logOnly && !loaded?.games ? (
          <>
            {include}
            <LogProgress
              item={sample}
              source={logs.source}
              resume={() => file.start(logs.source, sample)}
              stop={() => {
                file.stop();
                choose(-1);
                filter(false);
              }}
              refresh={logs.refresh}
            />
          </>
        ) : (
          <Selection
            key={slot}
            {...chosen}
            selection={selections[slot] ?? {}}
            update={(patch) =>
              setSelections((all) => ({
                ...all,
                [slot]: { ...all[slot], ...patch },
              }))
            }
            selfContainedCard={source.selfContainedCard}
            wording={source.split?.standalone ?? wording}
            include={include}
            links={links}
            files={files}
            scope={scope}
            collection={plot ? undefined : collection}
            choose={pick}
          />
        )}
      </div>
    </Sheet>
  );
}
