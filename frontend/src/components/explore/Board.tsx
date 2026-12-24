import Icon from "./Icon";
import Art from "./Art";
import usePresentation from "../../hooks/usePresentation";
import {
  useCallback,
  useLayoutEffect,
  useContext,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import type {
  Game,
  GameResult,
  ResultRow,
  GameRequest,
} from "../../api/search";
import { plural } from "../../lib/resultDisplay";
import { describeScope } from "../../lib/search";
import { Settings, pageSizes } from "../../hooks/preferences";
import { normalize } from "../builder/inputs";
import { GameLog } from "./Games";
import { gameValue, loadGames, type SampleRow } from "./logs";
import { useCollection } from "./collection";
import QuickBoard from "./QuickBoard";
import { families, follow } from "./split";
import Share from "./Share";
import QueryBar from "../QueryBar";

import {
  requestedColumns,
  tableColumns,
  name,
  signed,
  type Column,
} from "./boardColumns";
import { BoardHeadline } from "./BoardHeadline";
import FormatMenu from "./FormatMenu";
import Columns from "./Columns";
import { definitionText } from "../../lib/definitionText";

function Person({
  item,
  cols,
  other,
  close,
}: {
  item: SampleRow;
  cols: Column[];
  other?: ResultRow;
  close: () => void;
}) {
  const { row, result } = item;
  const [full, expand] = useState(false),
    [view, change] = useState("Overview");
  const [games, set] = useState<Game[]>(),
    [issue, fail] = useState(""),
    [attempt, retry] = useState(0);
  const modal = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const el = modal.current!;
    el.showModal();
    function restore() {
      if (!history.state?.nbaPerson) close();
      else if (!history.state.full) expand(false);
    }
    window.addEventListener("popstate", restore);
    return () => {
      el.close();
      window.removeEventListener("popstate", restore);
    };
  }, [close]);
  useEffect(() => {
    const c = new AbortController();
    const timer = setTimeout(
      () =>
        loadGames(item, AbortSignal.any([c.signal, AbortSignal.timeout(40000)]))
          .then((data) => {
            if (!c.signal.aborted) set(data);
          })
          .catch((e) => {
            if (!c.signal.aborted) fail(e.message);
          }),
      40,
    );
    return () => {
      clearTimeout(timer);
      c.abort();
    };
  }, [item, attempt]);
  const metric = result.request.metric;
  const values = games?.map((g) => gameValue(g, metric));
  const [threshold, limit] = useState(20);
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
            }}
          >
            Full view ↗
          </button>
        )}
      </div>
      <small>{describeScope(result.request, result.identities)}</small>
      <h2>{name(row)}</h2>
      <p>
        {row.rank && "#" + row.rank + " · "}
        {row.sample.performances} games · {cols[0].show(row)} {cols[0].title}
      </p>
      {full && (
        <nav>
          {["Overview", "Game log", "Stats", "Compare"].map((k) => (
            <button aria-pressed={view === k} key={k} onClick={() => change(k)}>
              {k}
            </button>
          ))}
        </nav>
      )}
      {(!full || view === "Overview") &&
      values?.length &&
      values.every((v) => typeof v === "number") &&
      ["pts", "ast", "reb", "fg3m"].includes(metric) ? (
        <label>
          <input
            aria-label="Threshold"
            type="number"
            value={threshold}
            onChange={(e) => limit(Number(e.target.value))}
          />
          + {metric.toUpperCase()} ·{" "}
          {values.filter((v) => Number(v) >= threshold).length} of{" "}
          {values.length} games
        </label>
      ) : null}
      {full && (view === "Stats" || view === "Compare") ? (
        <table>
          <thead>
            <tr>
              <th>Measure</th>
              <th>{name(row)}</th>
              {view === "Compare" && other && <th>{name(other)}</th>}
            </tr>
          </thead>
          <tbody>
            {cols.map((k) => (
              <tr key={k.key}>
                <th>{k.title}</th>
                <td>{k.show(row)}</td>
                {view === "Compare" && other && <td>{k.show(other)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      <div hidden={full && !["Overview", "Game log"].includes(view)}>
        {games ? (
          <GameLog
            games={games}
            result={result}
            metric={metric}
            hide={() => history.back()}
          />
        ) : issue ? (
          <p role="alert">
            {issue}
            <button
              onClick={() => {
                fail("");
                retry(attempt + 1);
              }}
            >
              Retry
            </button>
          </p>
        ) : (
          <p role="status">Loading games…</p>
        )}
      </div>
    </dialog>
  );
}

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
  edit: () => void;
  ask: (text: string) => void;
  refresh: () => void;
  apply: (q: GameRequest) => void;
  steps: { title: string; go: () => void }[];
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
  const { data, busy, error, changed, more, cancel } = useCollection(
    result,
    size,
  );
  const resume = changed ? (
    <button onClick={refresh}>Run on latest data</button>
  ) : (
    <button onClick={() => more()}>Resume</button>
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
  const [text, type] = useState(""),
    [problem, fail] = useState("");
  function submit(words: string) {
    const next = follow(q, words);
    if (next) apply(next);
    else
      fail(
        "Which condition or measure should change? Use Quick edit to choose the field.",
      );
  }
  const requested = requestedColumns(data);
  const cols = tableColumns(data, requested, family, prefs.mine);
  const separateGP = !cols.some((c) => c.key === "games");
  const pool = data.rows.map((row, drill) => ({
    row,
    drill,
    result: data,
    label: name(row),
  }));
  const total = q.limit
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
    direction(key === sort ? !asc : key === "Name");
    page(0);
    if (data.has_more) more();
  }
  const index = find.trim()
    ? sorted.findIndex((x) => normalize(x.label).includes(normalize(find)))
    : -1;
  const offset = index >= 0 ? Math.floor(index / size) * size : start;
  const visible = sorted.slice(offset, offset + size);
  const header = (key: string, title: string, description?: string) => (
    <th
      scope="col"
      key={key}
      className={key === primary.key ? "featured" : ""}
      aria-sort={
        sort === key && !data.has_more
          ? asc
            ? "ascending"
            : "descending"
          : "none"
      }
    >
      <button title={description} onClick={() => sortBy(key)}>
        {title}
        {sort === key && !data.has_more ? (asc ? " ↑" : " ↓") : ""}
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
  const shownStyle = card === "Comparison" && !canCompare ? "Classic" : card;
  const heading = ranked
    ? q.rank === "asc"
      ? "Lowest " + primary.title
      : primary.title + " leaders"
    : total === 1 &&
        (q.subject === "team" ? q.team_ids : q.player_ids)?.length !== 2
      ? "Stat line"
      : "Comparison";
  return (
    <div className="explore">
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
        <article
          className={"answerCard " + shownStyle}
          style={{ "--ink": accent(team) } as CSSProperties}
        >
          <BoardHeadline
            result={data}
            columns={requested}
            style={shownStyle}
            heading={heading}
            total={total}
          />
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
            <section className="subpanel">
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
            </section>
          )}
          {panel === "more" && (
            <section className="subpanel">
              <FormatMenu
                card={card}
                style={style}
                family={family}
                select={changeTable}
                mine={() => open("mine")}
                canCompare={canCompare}
              />
              <h3>Question</h3>
              <button onClick={edit}>Edit conditions in Guided</button>
              {manage}
              {steps.length > 0 && (
                <>
                  <h3>Search steps</h3>
                  {steps.map((step, i) => (
                    <button key={i} onClick={step.go}>
                      {step.title}
                    </button>
                  ))}
                </>
              )}
            </section>
          )}
          {panel === "share" &&
            (data.has_more ? (
              <p role="status">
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
                key={sort + asc}
                result={result}
                wording={wording}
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
                    ...cols.map((c, i) => ({ name: c.title, featured: !i })),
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
            <small>
              {plural(total, q.subject === "team" ? "team" : "player")}
            </small>
          </div>
          {total > 10 && (
            <div className="spread">
              <input
                type="search"
                aria-label="Find within results"
                placeholder="Find within results"
                value={find}
                onChange={(e) => {
                  filter(e.target.value);
                  if (e.target.value && data.has_more) more();
                }}
              />
              <select
                aria-label="Rows per page"
                value={size}
                onChange={(e) => {
                  const n = Number(e.target.value);
                  resize(n);
                  page(0);
                  more(n);
                }}
              >
                {[...new Set([...pageSizes, size])]
                  .sort((a, b) => a - b)
                  .map((n) => (
                    <option key={n} value={n}>
                      {n} rows
                    </option>
                  ))}
              </select>
            </div>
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
            <p role="alert">
              {error}
              {resume}
            </p>
          )}
          <div className="pan">
            <table className="board">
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
                          {r.rank}
                          {(r.tied ?? 0) > 1 ? "=" : ""}
                        </td>
                      )}
                      <th>
                        <button
                          onClick={(e) => {
                            trigger.current = e.currentTarget;
                            history.pushState(
                              { ...history.state, nbaPerson: true },
                              "",
                            );
                            inspect(item);
                          }}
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
                                thumbnail={
                                  prefs.art === "Headshots" && !!r.player_id
                                }
                                label={badge}
                              />
                            </span>
                          )}{" "}
                          {name(r)}
                        </button>
                      </th>
                      {separateGP && <td>{r.sample.performances}</td>}
                      {cols.map((k, j) => (
                        <td key={k.key} className={!j ? "featured" : ""}>
                          {k.show(r)}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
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
            {["What counted?", "Follow up"].map((v) => (
              <button
                key={v}
                aria-expanded={panel === v}
                onClick={() => toggle(v)}
              >
                {v}
              </button>
            ))}
          </nav>
          {panel === "What counted?" && (
            <section className="subpanel">
              <h4>Qualifying sample</h4>
              <p>{describeScope(q, data.identities)}</p>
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
                    {name(data.rows[0])} relative to {name(data.rows[1])}. A
                    zero baseline has no defined percent change.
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
              <p>Choose a row to inspect the games behind it.</p>
            </section>
          )}
          {panel === "Follow up" && (
            <form
              className="subpanel"
              onSubmit={(e) => {
                e.preventDefault();
                submit(text);
              }}
            >
              <label>
                Follow up
                <input
                  autoFocus
                  value={text}
                  onChange={(e) => type(e.target.value)}
                />
              </label>
              <button>Apply</button>
              {prefs.follow &&
                [
                  "Wins only",
                  "Road games",
                  "Rank by assists",
                  "Remove the minimum",
                ]
                  .filter((x) => follow(q, x))
                  .map((v) => (
                    <button key={v} type="button" onClick={() => submit(v)}>
                      {v}
                    </button>
                  ))}
              {problem && <p role="alert">{problem}</p>}
            </form>
          )}
          {selected && (
            <Person
              item={selected}
              cols={cols}
              close={close}
              other={pool.find((x) => x.drill !== selected.drill)?.row}
            />
          )}
        </section>
      </div>
    </div>
  );
}
