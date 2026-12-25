import type { SearchStep } from "../../hooks/useSearch";
import { Sheet } from "./Controls";
import CoverageNote from "./CoverageNote";
import { gamePrompts } from "./prompts";
import FollowUp from "./FollowUp";
import { gameChanges } from "./refine";
import WideTable from "./WideTable";
import RetryButton from "../RetryButton";
import Icon from "./Icon";
import Art from "./Art";
import usePresentation from "../../hooks/usePresentation";
import {
  useCallback,
  useLayoutEffect,
  useContext,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
} from "react";
import type { GameResult, ResultRow, GameRequest } from "../../api/search";
import { plural } from "../../lib/resultDisplay";
import { describeScope, matchupStat } from "../../lib/search";
import { Settings } from "../../hooks/preferences";
import BoardTools from "./BoardTools";
import { findRow } from "./leader";
import type { SampleRow } from "./logs";
import Person from "./Person";
import Chart from "./Chart";
import useGameLogs from "./useGameLogs";
import { useCollection } from "./collection";
import QuickBoard from "./QuickBoard";
import { families } from "./split";
import Share from "./Share";
import QueryBar from "../QueryBar";

import { requestedColumns, tableColumns, name, signed } from "./boardColumns";
import { BoardHeadline } from "./BoardHeadline";
import FormatMenu from "./FormatMenu";
import Columns from "./Columns";
import { definitionText } from "../../lib/definitionText";

function operandName(data: GameResult, id: number) {
  const row = data.rows.find(
    (r) => (data.request.subject === "team" ? r.team_id : r.player_id) === id,
  );
  return row ? name(row) : "#" + id;
}

const desktop = window.matchMedia?.("(min-width:1200px)");
function watchDesktop(update: () => void) {
  desktop?.addEventListener?.("change", update);
  return () => desktop?.removeEventListener?.("change", update);
}
const isDesktop = () => !!desktop?.matches;

export default function Board({
  result,
  save,
  bookmarked,
  manage,
  initialSize,
  edit,
  ask,
  refresh,
  apply,
  steps,
  wording,
  english,
  back,
}: {
  result: GameResult;
  save: () => void;
  bookmarked: boolean;
  manage?: React.ReactNode;
  initialSize?: number;
  edit: (draft?: GameRequest) => void;
  ask: (text: string) => void;
  refresh: () => void;
  apply: (q: GameRequest) => void;
  steps: SearchStep[];
  wording: string;
  english?: string;
  back?: () => void;
}) {
  const { prefs, accent, update } = useContext(Settings);
  const [size, resize] = usePresentation(
      result,
      "size",
      initialSize ?? prefs.size,
    ),
    [start, page] = usePresentation(result, "page", 0);
  const { data, busy, error, changed, more, cancel, retryAt } = useCollection(
    result,
    size,
  );
  const resume = changed ? (
    <button onClick={refresh}>Run on latest data</button>
  ) : (
    <RetryButton until={retryAt} label="Resume" onClick={() => more()} />
  );
  const q = data.request;
  const [selected, inspect] = useState<SampleRow>();
  const [sort, order] = usePresentation(result, "sort", ""),
    [asc, direction] = usePresentation(result, "asc", false);
  const [find, filter] = usePresentation(result, "find", ""),
    [panel, open] = useState("");
  const [draft, write] = useState(english ?? definitionText(result.request));
  const [family, setFamily] = usePresentation(result, "family", "Compact");
  const [card, style] = usePresentation(result, "card", prefs.card);
  function changeTable(next: string) {
    setFamily(next);
    if (
      !requestedColumns(data).some((c) => c.key === sort) &&
      sort !== "Name" &&
      sort !== "GP"
    ) {
      order("");
      direction(false);
    }
  }
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => inspect(undefined), []);
  useLayoutEffect(() => {
    if (!selected) trigger.current?.focus({ preventScroll: true });
  }, [selected]);
  const requested = requestedColumns(data);
  const wide = useSyncExternalStore(watchDesktop, isDesktop);
  const expanded =
    family === "Compact" &&
    q.rank &&
    !q.analysis &&
    q.calculation !== "record" &&
    (wide ||
      (sort.startsWith("line_") && !families.Compact.includes(sort.slice(5))));
  const cols = expanded
    ? tableColumns(data, requested, "Mine", [
        ...families.Compact,
        "minutes",
        "fg_pct",
        "fg3_pct",
        "ts_pct",
      ])
    : tableColumns(data, requested, family, prefs.mine);
  const gameSource = useGameLogs(
    result,
    family === "Compact" ? undefined : cols.map((c) => c.metric),
  );
  const separateGP = !cols.some((c) => c.key === "games");
  const seen = new Set<string>();
  const collisions = new Set<string>();
  for (const row of data.rows) {
    const key = name(row);
    if (seen.has(key)) collisions.add(key);
    seen.add(key);
  }
  const pool = data.rows.map((row, drill) => ({
    row,
    drill,
    key: "group " + drill,
    result: data,
    label:
      name(row) +
      (collisions.has(name(row)) ? " #" + (row.player_id ?? row.team_id) : ""),
  }));
  function show(item: SampleRow, button?: HTMLButtonElement) {
    if (button) trigger.current = button;
    history.pushState({ ...history.state, nbaPerson: true }, "");
    inspect(item);
    gameSource.expand(item, false, true);
  }
  const total =
    q.limit && !q.include_ties
      ? Math.min(data.group_count, q.limit)
      : data.group_count;
  const primary = cols[0],
    leader = data.rows[0];
  const sorted = pool.slice();
  const column = cols.find((c) => c.key === sort);
  if (sort && !data.has_more)
    sorted.sort((a, b) => {
      const value = (r: ResultRow) =>
        column
          ? column.get(r)
          : sort === "GP"
            ? r.sample.performances
            : name(r);
      const x = value(a.row),
        y = value(b.row);
      return (
        (x == null || y == null
          ? Number(x == null) - Number(y == null)
          : (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1)) || a.drill - b.drill
      );
    });
  function sortBy(key: string) {
    if (changed) return;
    order(key);
    direction(
      !sort && key === primary.key && q.rank
        ? q.rank === "desc"
        : key === sort
          ? !asc
          : key === "Name",
    );
    page(0);
    if (data.has_more) more();
  }
  const index = findRow(sorted, find);
  const board = useRef<HTMLTableElement>(null);
  const offset = index >= 0 ? Math.floor(index / size) * size : start;
  const visible = sorted.slice(offset, offset + size);
  const header = (key: string, title: string, description?: string) => (
    <th
      scope="col"
      key={key}
      className={
        key === "Name"
          ? "identity"
          : key === primary.key
            ? "featured"
            : requested.some((c) => c.key === key)
              ? "requested"
              : ""
      }
      aria-sort={
        !sort && key === primary.key && q.rank
          ? q.rank === "desc"
            ? "descending"
            : "ascending"
          : sort === key && !data.has_more
            ? asc
              ? "ascending"
              : "descending"
            : "none"
      }
    >
      <button aria-description={description} onClick={() => sortBy(key)}>
        {title}
        {!sort && key === primary.key && q.rank ? (
          <span aria-hidden="true">{q.rank === "desc" ? " ↓" : " ↑"}</span>
        ) : sort === key && !data.has_more ? (
          asc ? (
            " ↑"
          ) : (
            " ↓"
          )
        ) : (
          ""
        )}
      </button>
    </th>
  );
  function toggle(k: string) {
    open(panel === k ? "" : k);
  }
  const ranked = !!q.rank;
  const team =
    !ranked && total === 1 && leader.team_abbrs?.length === 1
      ? leader.team_abbrs[0]
      : undefined;
  const canCompare = !ranked && total >= 2 && total <= 6 && !data.has_more;
  const chartable =
    !ranked &&
    total <= 12 &&
    !data.has_more &&
    data.rows.every(
      (r) =>
        r.sample.performances > 0 &&
        (r.line?.pts != null || r.line?.ast != null || r.line?.reb != null),
    );
  const shownStyle = card === "Comparison" && !canCompare ? "Classic" : card;
  const heading = ranked
    ? q.rank === "asc"
      ? "Lowest " + primary.title
      : primary.title === "PPG"
        ? "Scoring leaders"
        : primary.title + " leaders"
    : total === 1 &&
        (q.subject === "team" ? q.team_ids : q.player_ids)?.length !== 2
      ? "Stat line"
      : "Comparison";
  return (
    <div className="explore" style={{ "--ink": accent(team) } as CSSProperties}>
      {panel === "question" ? (
        <QueryBar
          value={draft}
          onChange={write}
          onSubmit={ask}
          disabled={false}
          actionLabel="Search"
        />
      ) : (
        <div className="askLine">
          {back && (
            <button aria-label="Previous answer" onClick={back}>
              <Icon name="back" />
            </button>
          )}
          {!back && <Icon name="search" size={18} />}
          <button className="wording" onClick={() => toggle("question")}>
            {wording}
          </button>
          <button aria-label="Quick edit" onClick={() => toggle("quick")}>
            <Icon name="edit" />
          </button>
        </div>
      )}
      {panel === "question" && (
        <button onClick={() => toggle("question")}>Cancel</button>
      )}
      {panel === "quick" && (
        <QuickBoard
          result={result}
          apply={apply}
          cancel={() => toggle("quick")}
          edit={edit}
        />
      )}
      <div className="layout">
        <article className={"answerCard " + shownStyle}>
          <BoardHeadline
            result={data}
            columns={requested}
            style={shownStyle}
            heading={heading}
            total={total}
          />
          <CoverageNote result={data} />
          <footer>
            <small>Through {data.cutoff}</small>
            <button
              aria-label="Save query"
              aria-pressed={bookmarked}
              onClick={save}
            >
              <Icon name="bookmark" filled={bookmarked} />
            </button>
            <button
              aria-label="Share"
              onClick={() => {
                toggle("share");
                if (data.has_more) more();
              }}
            >
              <Icon name="share" />
            </button>
            <button aria-label="More options" onClick={() => toggle("more")}>
              <Icon name="more" />
            </button>
          </footer>
          {panel === "mine" && (
            <Sheet title="My columns" close={() => open("more")} action="Back">
              <div className="sheetBody">
                <Columns
                  initial={prefs.mine}
                  options={[...new Set(Object.values(families).flat())]}
                  apply={(mine) => {
                    update({ mine });
                    changeTable("Mine");
                    open("");
                  }}
                  cancel={() => open("more")}
                />
              </div>
            </Sheet>
          )}
          {panel === "more" && (
            <FormatMenu
              steps={steps}
              close={() => open("")}
              quick={() => open("quick")}
              back={back}
              edit={() => edit()}
              manage={manage}
              style={style}
              summary={wording}
              card={card}
              canCompare={canCompare}
              table={{ family, select: changeTable, mine: () => open("mine") }}
            />
          )}
          {panel === "share" &&
            (data.has_more ? (
              <p role="status" className="collectionStatus">
                {error ||
                  "Gathering all " +
                    total +
                    " results · " +
                    data.rows.length +
                    " ready "}
                {busy ? <button onClick={cancel}>Cancel</button> : resume}
              </p>
            ) : (
              <Share
                selfContainedCard
                key={sort + asc}
                result={result}
                logs={
                  chartable
                    ? {
                        samples: pool,
                        source: gameSource,
                        refresh,
                      }
                    : undefined
                }
                wording={wording}
                english={english}
                label={
                  heading +
                  (sort
                    ? " · Sorted by " +
                      (column?.title || sort) +
                      (asc ? " ascending" : " descending")
                    : "")
                }
                close={() => toggle("share")}
                data={{ ...data, rows: sorted.map((x) => x.row) }}
                grid={{
                  columns: [
                    ...(ranked ? [{ name: "#", fixed: true }] : []),
                    {
                      name: q.subject === "team" ? "Team" : "Player",
                      fixed: true,
                    },
                    ...(separateGP ? [{ name: "GP", fixed: true }] : []),
                    ...cols.map((c, i) => ({
                      name: c.title,
                      metric: c.metric,
                      featured: !i,
                      rankBy: !!ranked && !i,
                    })),
                  ],
                  rows: sorted.map(({ row: r }) => [
                    ...(ranked
                      ? [String(r.rank) + ((r.tied ?? 0) > 1 ? "=" : "")]
                      : []),
                    name(r),
                    ...(separateGP ? [String(r.sample.performances)] : []),
                    ...cols.map((c) => c.show(r)),
                  ]),
                }}
              />
            ))}
        </article>
        <section className="evidence">
          <div className="spread">
            <h3>{heading}</h3>
            {total > 10 ? (
              <button
                type="button"
                className="boardDepth"
                aria-pressed={family !== "Compact"}
                onClick={() =>
                  changeTable(family === "Compact" ? "Extended" : "Compact")
                }
              >
                {family === "Compact" ? "More stats" : "Compact"}{" "}
                <Icon name="forward" size={13} />
              </button>
            ) : (
              <small>
                {plural(total, q.subject === "team" ? "team" : "player")}
              </small>
            )}
          </div>
          {total > 10 && (
            <BoardTools
              count={total}
              noun={q.subject === "team" ? "team" : "player"}
              size={size}
              resize={(n) => {
                resize(n);
                page(0);
                more(n);
              }}
              index={index}
              needMore={!!data.has_more && !error && !busy}
              more={() => more()}
              find={find}
              filter={filter}
              focusMatch={() => {
                const target = board.current?.querySelector<HTMLButtonElement>(
                  'tr[aria-selected="true"] th button',
                );
                target?.focus();
                target?.scrollIntoView?.({
                  block: "center",
                  inline: "nearest",
                });
              }}
            />
          )}
          {find && index < 0 && !data.has_more && (
            <p>No match in this result</p>
          )}
          {busy && panel !== "share" && (
            <p role="status">
              Loading results · {pool.length} of {total}{" "}
              <button onClick={cancel}>Cancel</button>
            </p>
          )}
          {error && panel !== "share" && (
            <p role="alert" className="collectionStatus">
              {error}
              {resume}
            </p>
          )}
          <WideTable owner={result} label="results">
            <table
              ref={board}
              className="board"
              data-ranked={ranked}
              data-compact={family === "Compact" && cols.length <= 3}
            >
              <thead>
                <tr>
                  {ranked && <th>#</th>}
                  {header("Name", q.subject === "team" ? "Team" : "Player")}
                  {separateGP && header("GP", "GP", "Games played")}
                  {cols.map((c) => header(c.key, c.title, c.description))}
                </tr>
              </thead>
              <tbody>
                {visible.map((item, i) => {
                  const r = item.row;
                  const badge =
                    prefs.art === "Headshots" && r.player_name
                      ? r.player_name
                          .split(" ")
                          .map((t) => t[0])
                          .slice(0, 2)
                          .join("")
                      : r.team_abbrs?.join("/") || "";
                  return (
                    <tr key={item.drill} aria-selected={offset + i === index}>
                      {ranked && (
                        <td>
                          {(r.tied ?? 0) > 1 ? "T" : ""}
                          {r.rank}
                        </td>
                      )}
                      <th>
                        <button
                          aria-label={[name(r), r.team_abbrs?.join(" / ")]
                            .filter(Boolean)
                            .join(" · ")}
                          title={name(r)}
                          onClick={(e) => show(item, e.currentTarget)}
                        >
                          {badge && (
                            <span
                              style={
                                {
                                  "--ink": accent(
                                    r.team_abbrs?.length === 1
                                      ? r.team_abbrs[0]
                                      : undefined,
                                  ),
                                } as CSSProperties
                              }
                            >
                              <Art
                                person={r.player_id}
                                team={
                                  r.team_abbrs?.length === 1
                                    ? r.team_abbrs[0]
                                    : undefined
                                }
                                kind={
                                  prefs.art === "Headshots" && !!r.player_id
                                    ? "thumbnail"
                                    : "mark"
                                }
                                label={badge}
                              />
                            </span>
                          )}{" "}
                          {ranked && r.player_name ? (
                            <>
                              <span className="rowFull">{name(r)}</span>
                              <span className="rowShort">
                                {name(r).replace(/^(\S)\S*\s+/u, "$1. ")}
                              </span>
                            </>
                          ) : (
                            name(r)
                          )}
                        </button>
                      </th>
                      {separateGP && <td>{r.sample.performances}</td>}
                      {cols.map((k, j) => (
                        <td
                          key={k.key}
                          className={
                            !j
                              ? "featured"
                              : j < requested.length
                                ? "requested"
                                : ""
                          }
                        >
                          {k.show(r)}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </WideTable>
          {(total > size || offset > 0) && (
            <nav className="spread">
              <button
                disabled={!offset}
                onClick={() => {
                  filter("");
                  page(offset - size);
                }}
              >
                Previous
              </button>
              {offset + 1}–{offset + visible.length} of {total}
              <button
                disabled={offset + size >= total || busy}
                onClick={() => {
                  filter("");
                  page(offset + size);
                  more(offset + 2 * size);
                }}
              >
                Next
              </button>
            </nav>
          )}
          <nav className="spread">
            {chartable && (
              <button
                aria-expanded={panel === "chart"}
                onClick={() => toggle("chart")}
              >
                <Icon name="chart" size={16} />
                {panel === "chart" ? "Hide chart" : "Show chart"}
              </button>
            )}
            {["What counted?", "Follow up"].map((v) => (
              <button
                key={v}
                data-follow={v === "Follow up" || undefined}
                aria-expanded={panel === v}
                onClick={() => toggle(v)}
              >
                {v}
              </button>
            ))}
          </nav>
          {panel === "chart" && (
            <Chart
              rows={pool}
              source={gameSource}
              refresh={refresh}
              reveal={(item) =>
                show(item, document.activeElement as HTMLButtonElement)
              }
            />
          )}
          {panel === "What counted?" && (
            <section className="sampleNotes">
              <p>{describeScope(q, data.identities)}</p>
              <p>Choose a row to see the games behind it.</p>
              <details>
                <summary>Calculation details</summary>
                {canCompare && !q.analysis && q.calculation === "average" && (
                  <ul>
                    {pool.map(
                      ({ row, label }) =>
                        row.sample.total != null && (
                          <li key={label}>
                            {label} · {row.sample.total} {matchupStat(q.metric)}{" "}
                            in {plural(row.sample.performances, "game")}
                          </li>
                        ),
                    )}
                  </ul>
                )}
                <p>
                  {data.matched.performances} matched ·{" "}
                  {data.qualified.performances} qualifying ·{" "}
                  {data.qualified_group_count ?? data.group_count} groups
                </p>
                {q.analysis?.top && (
                  <p>
                    Top {q.analysis.top} ranks including cutoff ties ·{" "}
                    {data.extra_ties ?? 0} extra rows
                  </p>
                )}
                {data.comparison && (
                  <>
                    <h4>Relative change</h4>
                    <p>
                      {operandName(data, data.comparison.first)} relative to{" "}
                      {operandName(data, data.comparison.second)}. A zero
                      baseline has no defined percent change.
                    </p>
                    {requested.map((col) => {
                      const delta = data.comparison?.relative[col.key];
                      return (
                        <p key={col.key}>
                          {col.title === "W–L" ? "Win %" : col.title} ·{" "}
                          {delta == null
                            ? "Undefined"
                            : signed(100 * delta) + "%"}
                        </p>
                      );
                    })}
                  </>
                )}
                <p>
                  Through {data.cutoff} · {data.generation}
                </p>
              </details>
              <button type="button" onClick={() => open("quick")}>
                Quick edit
              </button>
            </section>
          )}
          {panel === "Follow up" && (
            <FollowUp
              current={q}
              changes={(text) => gameChanges(q, text)}
              examples={gamePrompts(q)}
              close={() => open("")}
              apply={apply}
              edit={() => open("quick")}
            />
          )}
          {selected && (
            <Person
              item={selected}
              cols={cols}
              close={close}
              peers={sorted}
              total={total}
              source={gameSource}
              wording={wording}
              busy={busy}
              error={error}
              retryAt={retryAt}
              more={() => more()}
              incomplete={data.has_more}
              refresh={refresh}
              openSearch={apply}
            />
          )}
        </section>
      </div>
    </div>
  );
}
