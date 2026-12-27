import { amount } from "../../lib/resultDisplay";
import { attendanceFor } from "../../lib/missedGames";
import { focusGame } from "../../lib/gameFocus";
import {
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { evidenceGames } from "../../lib/studyGames";
import WideTable from "../explore/WideTable";
import {
  comparisonBasis,
  comparisonEvidence,
  studyPrecision,
} from "../explore/studyPair";
import { clockBounds } from "../explore/studyRates";
import { countSeason, nearTen, seasonRecords } from "../explore/studyRoster";
import { featured, studyColumns, studyHeader } from "../explore/studyCard";
import { shortDate } from "../explore/gameScope";
import { BoxLink } from "../explore/Games";
import SourceRecord from "./SourceRecord";
import type { SearchPage } from "../../api/search";
import {
  name,
  columnLabel,
  rateLabels,
  format,
  inspectionValue,
  outcomeRange,
  bounds,
  possibilities,
} from "../../lib/studyDisplay";
import type { StudyResult, StudyRow, Support } from "../../api/study";
import { Button } from "../../design-system";
import {
  describeStage,
  readable,
  sampleScope,
  shapes,
  type Shape,
} from "../../lib/studies";
import ResultActions from "../ResultActions";
import ResultShell from "../results/primitives/ResultShell";
import styles from "./Study.module.css";

type Props = {
  hideTable?: boolean;
  milestone?: string;
  possibleGames?: import("../explore/studyStory").StudyStory["possibleGames"];
  allRecords?: Support[];
  scrollOwner?: object;
  tableTools?: ReactNode;
  highlight?: number;
  tools?: (definition: ReactNode) => ReactNode;
  result: StudyResult;
  onOpen: (page: SearchPage) => void;
  onPage: (page: SearchPage) => void;
  onBack?(): void;
};
function Value({
  r,
  k,
  row,
  summary,
  labels,
}: {
  r: StudyResult;
  k: string;
  row: StudyRow;
  summary?: Props["possibleGames"];
  labels?: Map<number, string>;
}) {
  const c = r.columns[k];
  const display = (v: string | number | null) =>
    c.unit === "date" && typeof v === "string"
      ? shortDate(v)
      : ((typeof v === "number"
          ? (labels?.get(v) ?? nearTen(r, k, v))
          : undefined) ?? format(v, c.unit, c.precision));
  const unsure = row.evidence.uncertain_measures.includes(k);
  const parts = rateLabels(row, k);
  const missing = row.missing.includes(k);
  if (summary?.key === k && unsure) {
    if (summary.options?.length === 2)
      return (
        <>
          <small>Possible</small>
          {summary.options.map((o) => o.value).join(" or ")}
        </>
      );
    const range = row.evidence.value_ranges[k];
    if (typeof range?.[0] === "number" && typeof range[1] === "number")
      return (
        <>
          <small>Possible range</small>
          {outcomeRange([range[0], range[1]], k, c.unit === "fraction")}
        </>
      );
  }
  return (
    <>
      {unsure
        ? "No exact value"
        : missing
          ? "Missing"
          : row.values[k] === null
            ? row.context.empty
              ? "—"
              : "Undefined"
            : display(row.values[k])}
      {parts?.some((v) => v != null) && (
        <small>{parts.map((v) => v ?? "unknown").join(" / ")}</small>
      )}
      {unsure && (
        <small className={styles.warn}>
          {possibilities(r, row, k) ?? "May change"}
        </small>
      )}
    </>
  );
}

function Abbreviated({ row, shape }: { row: StudyRow; shape?: Shape }) {
  const position = row.evidence.verified_rank;
  return (
    <div className={styles.box}>
      <strong>
        {name(row)}
        {position != null &&
          " · " + (row.rank == null ? "Provisional rank " : "Rank ") + position}
        {row.tied && row.tied > 1 ? " · " + row.tied + " tied" : null}
      </strong>
      <span>
        {Object.entries(row.values)
          .map(([k, v]) => {
            const interval = row.evidence.value_ranges[k];
            const display = (x: number | string | null) =>
              typeof x === "number" ? Number(x.toFixed(5)) : (x ?? "—");
            const value = interval
              ? "within " + bounds(interval, "number", 5)
              : row.evidence.uncertain_measures.includes(k)
                ? "no exact value"
                : display(v);
            return (shape?.labels[k] ?? readable(k)) + " " + value;
          })
          .join(" · ")}
      </span>
      {row.context.as_of_date && (
        <small>
          Season through {row.context.as_of_date} · {row.context.games_played}{" "}
          games
        </small>
      )}
      {!row.evidence.membership_complete && (
        <small className={styles.warn}>Membership uncertain</small>
      )}
    </div>
  );
}

function Evidence({
  comparison,
  result,
  record,
  sources,
  position,
  current,
  navigation,
  records,
  pageOnly,
  returnTo,
}: {
  comparison?: ReturnType<typeof comparisonEvidence>;
  result: StudyResult;
  record: Support;
  sources: Map<string, Shape>;
  position: number;
  current: boolean;
  navigation: ReturnType<ReturnType<typeof evidenceGames>>;
  records: Support[];
  pageOnly: boolean;
  returnTo: (position: number) => void;
}) {
  const g = record.game;
  const stage = result.request.stages.find((s) => s.name === record.stage);
  return (
    <article
      className={styles.box}
      aria-current={current || undefined}
      data-record={position}
    >
      <strong>
        {g
          ? shortDate(g.game_date) + " · " + (g.player_name ?? g.team_abbr)
          : readable(record.stage)}
        {g && result.stages.length > 1 && (
          <small>
            {comparison?.label(record.stage, g.player_id) ??
              readable(record.stage)}
          </small>
        )}
      </strong>
      {g && (
        <SourceRecord
          record={record}
          game={g}
          stage={stage?.kind === "games" ? stage : undefined}
        />
      )}
      {g && navigation && stage?.kind === "games" && (
        <BoxLink
          game={g}
          games={navigation.games}
          onReturn={(index) => returnTo(navigation.positions[index])}
          pageOnly={pageOnly}
          result={{
            generation: result.generation,
            request: stage,
            records,
            caption:
              record.stage +
              " · " +
              describeStage(stage, sources.get(record.stage)) +
              (result.support?.scope ? " · " + result.support.scope : ""),
          }}
        />
      )}
      {record.rating && <Abbreviated row={record.rating} />}
      {record.links?.map((l) => (
        <details key={l.stage}>
          <summary>
            {readable(l.stage)} · {name(l.row)}
          </summary>
          <Abbreviated row={l.row} shape={sources.get(l.stage)} />
        </details>
      ))}
    </article>
  );
}

export default function StudyAnswer({
  allRecords,
  hideTable,
  milestone,
  possibleGames,
  result: r,
  scrollOwner,
  tableTools,
  highlight,
  tools,
  onBack,
  onOpen,
  onPage,
}: Props) {
  const compact = !!tools;
  const page = {
    request: r.request,
    generation: r.generation,
    view: r.view,
    page_size: r.page_size,
  };
  const sources = shapes(r.request.stages);
  const current = r.request.stages.find((s) => s.name === r.view)!;
  const note = r.stages.find((s) => s.name === r.view)!;
  const total = r.support?.count ?? r.group_count;
  const records = allRecords ?? r.support?.records;
  const navigation = useMemo(() => evidenceGames(records ?? []), [records]);
  const list = useRef<HTMLDivElement>(null);
  const [returned, select] = useState<{ position: number }>();
  const pending = useRef(false);
  useLayoutEffect(() => {
    if (!pending.current || !returned) return;
    const trigger = list.current?.querySelector<HTMLButtonElement>(
      '[data-record="' + returned.position + '"] .boxLink',
    );
    if (!trigger) return;
    pending.current = false;
    focusGame(trigger);
  }, [returned, r]);
  const ranking = milestone ? undefined : current.rank;
  const nouns: Record<string, string> = {
    player: "player",
    team: "team",
    season: "season",
    move: "team change",
    window: "window",
  };
  const noun = note.keys.includes("move")
    ? "team change"
    : note.keys.includes("window")
      ? "window"
      : note.keys.length === 1
        ? (nouns[note.keys[0]] ?? "group")
        : "group";
  const attendance = attendanceFor(r);
  const season = compact ? countSeason(r) : undefined;
  const byTeam = compact && seasonRecords(r);
  const reported =
    byTeam &&
    r.drill != null &&
    r.rows.length === 1 &&
    r.support?.count === 1 &&
    !r.support.links.length &&
    r.support.records.length === 1 &&
    r.support.records[0].stage === r.view &&
    r.support.records[0].rating?.keys.team === r.rows[0].keys.team &&
    r.support.records[0].rating?.keys.season === r.rows[0].keys.season &&
    !r.support.records[0].game &&
    !r.support.records[0].links?.length
      ? r.support.records[0].rating
      : undefined;
  const rowName = (row: StudyRow) =>
    byTeam
      ? row.labels.team
      : attendance
        ? "Games"
        : milestone
          ? row.labels.player
          : (season ?? name(row));
  const primary = compact ? featured(r)[0] : undefined;
  const comparison = compact ? comparisonEvidence(r) : undefined;
  const precision = compact ? studyPrecision(r) : undefined;
  const preferred = [
    ranking?.column,
    ...(ranking?.percentile ? ["percentile"] : []),
    ...(current.compute ?? []).map((f) => f.id),
  ];
  const columns = compact
    ? studyColumns(r, milestone)
    : [
        ...new Set([
          ...preferred.filter((v): v is string => !!v),
          ...Object.keys(r.columns),
        ]),
      ];
  // A provisional field has two distinct questions: where a player sits
  // on verified results and which positions remain possible. Share the
  // common cutoff warning, but keep every interval beside its player.
  const ranges =
    compact &&
    ranking &&
    !ranking.within?.length &&
    !r.rank_complete &&
    r.rows.length > 0 &&
    r.rows.every(
      ({ evidence: e }) =>
        e.rank_range &&
        e.verified_rank != null &&
        e.eligibility_complete &&
        !e.position_complete &&
        !e.ties_complete,
    );
  const conservative = ranges && clockBounds(current);
  const sortKey = r.order_by?.replace(/^-/, "");
  const sortable = compact && r.drill == null && total > 1;
  const direction = r.order_by?.startsWith("-") ? "descending" : "ascending";
  function orderBy(key?: string) {
    onPage({
      ...page,
      offset: 0,
      order_by: key ? (r.order_by === "-" + key ? key : "-" + key) : undefined,
    });
  }
  const inspect = (i: number) => onOpen({ ...page, drill: i });
  const move = (offset: number) =>
    onPage({
      ...page,
      order_by: r.order_by,
      offset,
      drill: r.drill ?? undefined,
    });
  function returnTo(position: number) {
    const row = position + (allRecords ? 0 : r.offset);
    pending.current = true;
    select({ position: row });
    if (allRecords) move(Math.floor(row / r.page_size) * r.page_size);
  }
  const definitions = (
    <>
      <div className={styles.header}>
        <div className={styles.row}>
          <h2>
            {r.drill != null
              ? name(r.rows[0])
              : r.group_count === 0
                ? r.complete
                  ? "No qualifying groups"
                  : "No confirmed groups"
                : r.group_count.toLocaleString() +
                  " " +
                  (r.group_count === 1 ? noun : noun + "s")}
          </h2>
          <span>Definitions v{r.definition_version}</span>
        </div>
        {r.request.stages.slice(0, r.stages.indexOf(note)).map((s) => (
          <p key={s.name}>
            <b>{s.name}</b> · {sampleScope(s, sources.get(s.name))}
          </p>
        ))}
        <p>{describeStage(current, sources.get(current.name))}</p>
        <nav aria-label="Analysis steps" className={styles.row}>
          {r.stages.map((s, i) => (
            <Button
              size="sm"
              key={s.name}
              aria-current={s.name === r.view ? "step" : undefined}
              variant={s.name === r.view ? "primary" : "secondary"}
              onClick={() => {
                if (s.name !== r.view || r.drill != null)
                  onOpen({ ...page, view: s.name });
              }}
              aria-disabled={s.name === r.view && r.drill == null}
            >
              {i + 1}. {s.name} · {s.groups}
            </Button>
          ))}
        </nav>
      </div>
      {(!r.complete || !!r.notes.length) && (
        <div role="note" className={r.complete ? styles.hint : styles.notice}>
          {!r.complete && (
            <strong>
              Partial coverage ·{" "}
              {!r.membership_complete
                ? "The qualifying groups may change."
                : r.rank_complete === false
                  ? "Membership confirmed. Ranks or ties may change."
                  : r.rank_complete
                    ? "Ranks confirmed. Check the marked values."
                    : "Membership confirmed. Check the marked values."}
            </strong>
          )}
          {r.notes.map((n, i) => (
            <p key={i}>{n}</p>
          ))}
          {!!r.withheld?.length && (
            <p>
              Withheld from this calculation · {r.withheld.map(name).join(", ")}
              .
            </p>
          )}
          {!!r.possible_entrants.length && (
            <p>
              Possible additions include{" "}
              {r.possible_entrants.map(name).join(", ")}.
            </p>
          )}
        </div>
      )}
      <details className={styles.section}>
        <summary>Samples, exclusions and definitions</summary>
        <div className={styles.stack}>
          {r.stages.map((s, i) => (
            <div key={s.name} className={styles.box}>
              <strong>
                {s.name} · {s.groups} groups ·{" "}
                {s.complete ? "Confirmed" : "Partial"}
                {s.cutoff && " · through " + s.cutoff}
              </strong>
              <p>{describeStage(r.request.stages[i], sources.get(s.name))}</p>
              {Object.entries(s.excluded).map(([key, n]) =>
                n > 0 ? (
                  <p key={key}>
                    {readable(key)} · {n}
                  </p>
                ) : null,
              )}
              {s.notes.map((text, j) => (
                <p key={j}>{text}</p>
              ))}
            </div>
          ))}
          {Object.entries(r.columns).map(([k, c]) => (
            <p key={k}>
              <strong>
                {columnLabel(r, k)}
                {columnLabel(r, k) !== c.unit && " · " + c.unit}
              </strong>{" "}
              {c.definition}
              {c.denominator ? " · Basis " + c.denominator : ""}
            </p>
          ))}
          <p>
            Source through {r.cutoff} · {r.generation}. A link reopens this
            version if it is still current. Saved searches use the latest
            available data.
          </p>
        </div>
      </details>
      {Object.entries(r.unmatched).map(([key, items]) =>
        items.length ? (
          <details className={styles.section} key={key}>
            <summary>
              {note.excluded[key + "_unmatched"]} unmatched in {key}
            </summary>
            <p>
              {items.map(name).join(", ")}
              {items.length < note.excluded[key + "_unmatched"] ? " …" : ""}.
              Open {key} to inspect that sample.
            </p>
          </details>
        ) : null,
      )}
      {!compact && (
        <ResultActions
          result={r}
          graphic={
            r.drill != null
              ? name(r.rows[0])
              : r.group_count + " " + (r.group_count === 1 ? noun : noun + "s")
          }
        />
      )}
    </>
  );
  const notes = <div className={styles.stack}>{definitions}</div>;
  if (hideTable && tools) return tools(notes);
  return (
    <ResultShell>
      <section
        aria-label="Analysis result"
        className={styles.answer + (compact ? " " + styles.compact : "")}
      >
        {onBack && (
          <div>
            <Button size="sm" onClick={onBack}>
              ← Back to results
            </Button>
          </div>
        )}
        {!compact && definitions}
        {!r.support && tableTools}
        {sortKey && (
          <div className={styles.row}>
            <span>
              Sorted by {columnLabel(r, sortKey)} · {direction}.{" "}
              {ranking && "Original ranks retained."}{" "}
              {(!r.complete ||
                r.rows.some((row) => row.values[sortKey] == null)) &&
                "Unknown values last."}
            </span>
            <Button size="sm" onClick={() => orderBy()}>
              Restore order
            </Button>
          </div>
        )}
        {ranges && (
          <p className={styles.ranges}>
            Ranks use verified results.{" "}
            {conservative
              ? "Bounds are conservative. Ties may change."
              : "Ties and places on the list may change."}
          </p>
        )}
        {!!r.rows.length && (
          <WideTable
            owner={scrollOwner ?? r}
            focusable
            className={styles.scroll}
            label="Grouped values"
          >
            <table
              data-ranges={ranges || undefined}
              data-comparison={
                (compact &&
                  (!!comparisonBasis(r) ||
                    (current.kind === "games" &&
                      (current.opposed ||
                        (current.by?.join() === "player" &&
                          current.rank &&
                          current.compute?.length))))) ||
                undefined
              }
            >
              <thead>
                <tr>
                  <th scope="col">
                    {ranking &&
                      (compact ? (
                        <span className={styles.rank}>Rank</span>
                      ) : (
                        "Rank · "
                      ))}
                    {note.keys
                      .filter(
                        (k) =>
                          (!milestone || k !== "window") &&
                          (!byTeam || k !== "season"),
                      )
                      .map((k) =>
                        compact
                          ? readable(k).replace(/^./, (c) => c.toUpperCase())
                          : readable(k),
                      )
                      .join(" · ") ||
                      (season ? "Season" : attendance ? "Sample" : "Group")}
                  </th>
                  {columns.map((k) => {
                    const header = studyHeader(r, k, compact);
                    return (
                      <th
                        scope="col"
                        key={k}
                        aria-sort={
                          sortable
                            ? k === sortKey
                              ? direction
                              : "none"
                            : undefined
                        }
                        className={k === primary ? styles.feature : undefined}
                      >
                        {sortable ? (
                          <button
                            type="button"
                            className={styles.sort}
                            data-column={k}
                            aria-description={r.columns[k].definition}
                            title={r.columns[k].definition}
                            onClick={() => orderBy(k)}
                            aria-label={"Sort by " + columnLabel(r, k)}
                          >
                            {header.label}{" "}
                            <span aria-hidden>
                              {k === sortKey
                                ? direction === "ascending"
                                  ? "↑"
                                  : "↓"
                                : "↕"}
                            </span>
                            {header.unit && <small>{header.unit}</small>}
                          </button>
                        ) : (
                          <>
                            {header.label}
                            {header.unit && <small>{header.unit}</small>}
                          </>
                        )}
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {r.rows.map((row, i) => {
                  const e = row.evidence;
                  return (
                    <tr
                      key={i}
                      aria-current={
                        (!r.support && i === highlight) || undefined
                      }
                    >
                      <th scope="row">
                        {ranges && (
                          <span className={styles.rank}>{e.verified_rank}</span>
                        )}
                        {!ranges &&
                          !milestone &&
                          (e.verified_rank != null || e.rank_range) && (
                            <div
                              data-tied={(row.tied ?? 0) > 1 || undefined}
                              className={
                                e.position_complete && e.ties_complete
                                  ? styles.rank
                                  : undefined
                              }
                            >
                              {e.verified_rank != null &&
                              !e.position_complete ? (
                                <small>
                                  #{e.verified_rank} on verified results
                                </small>
                              ) : (
                                e.verified_rank
                              )}
                              {!e.position_complete && (
                                <small className={styles.warn}>
                                  {e.verified_rank == null
                                    ? "Possible rank "
                                    : "Provisional "}
                                  {e.rank_range?.join("–")}
                                </small>
                              )}
                              {!e.ties_complete ? (
                                <small className={styles.warn}>
                                  Ties uncertain
                                </small>
                              ) : row.tied && row.tied > 1 ? (
                                " · " + row.tied + " tied"
                              ) : null}
                            </div>
                          )}
                        {r.drill != null || row.context.empty ? (
                          rowName(row)
                        ) : (
                          <button
                            type="button"
                            className={styles.link}
                            onClick={() =>
                              inspect(row.drill_index ?? r.offset + i)
                            }
                          >
                            {rowName(row)}
                            {milestone && (
                              <small className={styles.drill}>
                                View supporting games →
                              </small>
                            )}
                            {possibleGames && (
                              <small className={styles.drill}>
                                View one possible game log →
                              </small>
                            )}
                          </button>
                        )}
                        {!!row.context.empty && (
                          <small>No qualifying games</small>
                        )}
                        {!!row.context.subtotal && <small>Subtotal</small>}
                        {!!row.context.from_team && (
                          <small>
                            {row.context.from_team} → {row.context.to_team} ·{" "}
                            {row.context.change_date}
                          </small>
                        )}
                        {ranges && (
                          <small className={styles.warn}>
                            {conservative ? "Bounds " : "Possible "}
                            {e.rank_range?.join("–")}
                          </small>
                        )}
                        {!ranges && !e.membership_complete && (
                          <small className={styles.warn}>
                            {!e.eligibility_complete
                              ? "May not qualify"
                              : "Membership uncertain"}
                          </small>
                        )}
                        {byTeam && (
                          <small>
                            {row.context.games_played} GP · {row.context.wins}–
                            {row.context.losses}
                          </small>
                        )}
                        {Object.entries(row.context)
                          .filter(
                            ([k]) =>
                              !(
                                byTeam &&
                                [
                                  "games_played",
                                  "wins",
                                  "losses",
                                  "as_of_date",
                                ].includes(k)
                              ) &&
                              !(
                                milestone &&
                                (k === "window_start" || k === "window_end")
                              ) &&
                              !(
                                compact &&
                                k === "window_size" &&
                                current.kind === "games" &&
                                current.window?.size === row.values.slots
                              ) &&
                              ![
                                "empty",
                                "subtotal",
                                "from_team",
                                "to_team",
                                "change_date",
                                "team_abbr",
                              ].includes(k),
                          )
                          .map(([k, v]) => (
                            <small key={k}>
                              {k === "boundary_date" &&
                              current.kind === "games" &&
                              current.boundary
                                ? "Cutoff"
                                : k === "games_played"
                                  ? "GP"
                                  : k === "as_of_date"
                                    ? "Through"
                                    : readable(k)}{" "}
                              {v}
                            </small>
                          ))}
                      </th>
                      {columns.map((k) => (
                        <td
                          key={k}
                          className={k === primary ? styles.feature : undefined}
                        >
                          <Value
                            r={r}
                            row={row}
                            k={k}
                            summary={possibleGames}
                            labels={
                              precision?.key === k
                                ? precision.labels
                                : undefined
                            }
                          />
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </WideTable>
        )}
        {(!compact || possibleGames) &&
          r.rows.length === 1 &&
          !!r.rows[0].evidence.outcomes?.length && (
            <details className={styles.section}>
              <summary>Possible combinations</summary>
              <ul>
                {r.rows[0].evidence.outcomes!.map((values, i) => (
                  <li key={i}>
                    {Object.entries(values)
                      .map(([k, v]) => {
                        const c = r.columns[k];
                        const value =
                          v === null
                            ? "undefined"
                            : typeof v === "string" && c?.unit === "date"
                              ? shortDate(v)
                              : c
                                ? inspectionValue(v, c.unit, c.precision)
                                : String(v);
                        return (
                          (c ? columnLabel(r, k) : readable(k)) + " " + value
                        );
                      })
                      .join(" · ")}
                  </li>
                ))}
              </ul>
            </details>
          )}
        {reported && (
          <details className={styles.section}>
            <summary>Reported rating</summary>
            <Abbreviated row={reported} />
          </details>
        )}
        {r.support && !reported && (
          <>
            {!compact && r.support.scope && <p>{r.support.scope}</p>}
            {r.support.links.length > 0 && (
              <details className={styles.section}>
                <summary>
                  Contributing groups · {r.support.linked_groups}
                </summary>
                {r.support.links.map((l, i) => (
                  <div key={i}>
                    <small>{l.stage}</small>
                    <Abbreviated row={l.row} shape={sources.get(l.stage)} />
                  </div>
                ))}
                {r.support.linked_groups > r.support.links.length && (
                  <p>
                    Showing the first {r.support.links.length}. Explore the
                    preceding steps for the full sets.
                  </p>
                )}
              </details>
            )}
            <h3>
              {possibleGames ? "One possible game log" : "Supporting records"} ·{" "}
              {amount(r.support.count)}
            </h3>
            {comparison && <p>{comparison.note}</p>}
            {tableTools}
            <div className={styles.records} ref={list}>
              {r.support.records.map((record, i) => (
                <Evidence
                  key={i}
                  result={r}
                  record={record}
                  comparison={comparison}
                  sources={sources}
                  position={r.offset + i}
                  current={
                    highlight != null
                      ? highlight === i
                      : returned?.position === r.offset + i
                  }
                  navigation={navigation(record)}
                  records={records ?? []}
                  pageOnly={(records?.length ?? 0) !== total}
                  returnTo={returnTo}
                />
              ))}
            </div>
          </>
        )}
        {!!total && (!compact || total > 5 || r.has_more || r.offset > 0) && (
          <nav aria-label="Analysis pages" className={styles.row}>
            <Button
              size="sm"
              disabled={!r.offset}
              onClick={() => move(Math.max(0, r.offset - r.page_size))}
            >
              Previous
            </Button>
            <span>
              {r.offset + 1}–{Math.min(total, r.offset + r.page_size)} of{" "}
              {total}
            </span>
            <Button
              size="sm"
              disabled={!r.has_more}
              onClick={() => move(r.offset + r.page_size)}
            >
              Next
            </Button>
            <label>
              Page size{" "}
              <select
                value={r.page_size}
                onChange={(e) =>
                  onPage({
                    ...page,
                    order_by: r.order_by,
                    drill: r.drill ?? undefined,
                    offset: 0,
                    page_size: Number(e.target.value),
                  })
                }
              >
                {[
                  ...new Set([
                    5,
                    10,
                    20,
                    25,
                    50,
                    ...(compact ? [100] : []),
                    r.page_size,
                  ]),
                ]
                  .sort((a, b) => a - b)
                  .map((n) => (
                    <option key={n}>{n}</option>
                  ))}
              </select>
            </label>
          </nav>
        )}
        {tools ? (
          tools(notes)
        ) : (
          <small>
            Through {r.cutoff} · {r.generation}
          </small>
        )}
      </section>
    </ResultShell>
  );
}
