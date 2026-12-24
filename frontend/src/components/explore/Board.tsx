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
import catalog from "../../api/statLines.json";
import { describeScope, metricLabel } from "../../lib/search";
import { valueText } from "../../lib/resultDisplay";
import { Settings, pageSizes } from "../../hooks/preferences";
import { normalize } from "../builder/inputs";
import { GameLog } from "./Games";
import { gameValue, loadGames, type SampleRow } from "./logs";
import { useCollection } from "./collection";
import { display, labels } from "./split";
import Share from "./Share";
import QueryBar from "../QueryBar";

type Column = {
  key: string;
  title: string;
  description: string;
  get: (r: ResultRow) => number | null | undefined;
  show: (r: ResultRow) => string;
};
function name(row: ResultRow) {
  return row.player_name || row.team_name || row.label || "All";
}
function columns(result: GameResult): Column[] {
  const q = result.request;
  if (q.analysis)
    return q.analysis.measures.map((k) => {
      const spec = catalog[k];
      return {
        key: k,
        title: k.startsWith("avg_")
          ? labels[spec.metric] || spec.unit
          : spec.unit === "fraction"
            ? spec.label
            : spec.unit,
        description: spec.label,
        get: (r) => r.values?.[k],
        show: (r) => {
          const n = r.values?.[k];
          return n == null
            ? r.missing?.includes(k)
              ? "Missing"
              : "Undefined"
            : spec.unit === "fraction"
              ? (100 * n).toFixed(2) + "%"
              : n.toFixed(spec.precision);
        },
      };
    });
  const first: Column = {
    key: "primary",
    title:
      q.calculation === "record"
        ? "W–L"
        : q.calculation === "average"
          ? labels[q.metric] || result.unit
          : q.calculation === "total"
            ? q.metric.toUpperCase()
            : result.unit,
    description: metricLabel(q.metric) + " · " + q.calculation,
    get: (r) => (typeof r.value === "number" ? r.value : null),
    show: (r) => valueText(result, r),
  };
  const other: Column[] = [
    "pts",
    "reb",
    "ast",
    "tov",
    "stl",
    "blk",
    "fg_pct",
    "fg3_pct",
    "ts_pct",
  ]
    .filter(
      (k) => k !== q.metric && result.rows.some((r) => r.line?.[k] != null),
    )
    .map((k) => ({
      key: k,
      title: labels[k],
      description: metricLabel(k as GameRequest["metric"]),
      get: (r) => r.line?.[k],
      show: (r) => display(r.line?.[k], k),
    }));
  return [first, ...other];
}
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
  edit,
  ask,
  refresh,
  wording,
  back,
}: {
  result: GameResult;
  save: () => void;
  edit: () => void;
  ask: (text: string) => void;
  refresh:()=>void;
  wording: string;
  back?: () => void;
}) {
  const { prefs, accent } = useContext(Settings);
  const [size, resize] = useState(prefs.size),
    [start, page] = useState(0);
  const { data, busy, error, changed, more, cancel } = useCollection(result, size);
  const resume=changed?<button onClick={refresh}>Run on latest data</button>:<button onClick={()=>more()}>Resume</button>
  const q = data.request;
  const [selected, inspect] = useState<SampleRow>();
  const [sort, order] = useState(""),
    [asc, direction] = useState(false);
  const [find, filter] = useState(""),
    [panel, open] = useState("");
  const [draft, write] = useState(wording);
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => inspect(undefined), []);
  useLayoutEffect(() => {
    if (!selected) trigger.current?.focus({ preventScroll: true });
  }, [selected]);
  const cols = columns(data);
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
    if(changed)return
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
    leader.team_abbrs?.length === 1 ? leader.team_abbrs[0] : undefined;
  const heroRows = ranked
    ? data.rows.filter((r) => r.rank === 1)
    : data.rows.slice(0, 5);
  const heading = ranked
    ? primary.title + " leaders"
    : total === 1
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
          {back && <button onClick={back}>‹</button>}
          <button className="wording" onClick={() => toggle("question")}>
            {wording}
          </button>
          <button aria-label="Edit search" onClick={edit}>
            ✎
          </button>
        </div>
      )}
      <div className="layout">
        <article
          className="answerCard"
          style={{ "--ink": accent(team) } as CSSProperties}
        >
          <div className="hero">
            <h4>{heading}</h4>
            {heroRows.map((r, i) => (
              <div key={i}>
                <h2>{name(r)}</h2>
                <div className="heroValue">
                  <strong>
                    {q.calculation === "average" &&
                    typeof r.value === "number" &&
                    !q.analysis
                      ? display(r.value, q.metric)
                      : primary.show(r)}
                  </strong>{" "}
                  {primary.title}
                </div>
                <small>
                  {r.sample.performances} games
                  {q.calculation === "average" && r.sample.total != null
                    ? " · " +
                      r.sample.total +
                      " " +
                      q.metric.toUpperCase() +
                      " total"
                    : ""}
                </small>
                {q.analysis && (
                  <div className="multi">
                    {cols.slice(1).map((k) => (
                      <b key={k.key}>
                        {k.show(r)} {k.title}
                      </b>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {ranked && leader.tied && leader.tied > 1 ? (
              <p>{leader.tied} tied for first</p>
            ) : null}
          </div>
          <p>{describeScope(q, data.identities)}</p>
          {data.notes
            .filter((n) => n !== "Regular season by default.")
            .map((n) => (
              <p key={n} className="note">
                {n}
              </p>
            ))}
          <footer>
            <small>Through {data.cutoff}</small>
            <button aria-label="Save query" onClick={save}>
              ♡
            </button>
            <button
              aria-label="Share"
              onClick={() => {
                toggle("share");
                if (data.has_more) more();
              }}
            >
              ⇧
            </button>
            <button aria-label="More options" onClick={() => toggle("more")}>
              •••
            </button>
          </footer>
          {panel === "more" && <button onClick={edit}>Edit conditions</button>}
          {panel === "share" &&
            (data.has_more ? (
              <p role="status">
                {error||("Gathering all "+total+" results · "+data.rows.length+" ready ")}
                {busy ? (
                  <button onClick={cancel}>Cancel</button>
                ) : (
                  resume
                )}
              </p>
            ) : (
              <Share
                key={sort + asc}
                result={result}
                wording={wording}
                label={heading+(sort?" · Sorted by "+(column?.title||sort)+(asc?" ascending":" descending"):"")}
                close={() => toggle("share")}
                data={{ ...data, rows: sorted.map((x) => x.row) }}
                grid={{
                  columns: [
                    ...(ranked ? [{ name: "#", fixed: true }] : []),
                    {
                      name: q.subject === "team" ? "Team" : "Player",
                      fixed: true,
                    },
                    { name: "GP", fixed: true },
                    ...cols.map((c, i) => ({ name: c.title, featured: !i })),
                  ],
                  rows: sorted.map(({ row: r }) => [
                    ...(ranked
                      ? [String(r.rank) + ((r.tied ?? 0) > 1 ? "=" : "")]
                      : []),
                    name(r),
                    String(r.sample.performances),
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
              {total} {q.subject === "team" ? "teams" : "players"}
            </small>
          </div>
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
              {pageSizes.map((n) => (
                <option key={n} value={n}>
                  {n} rows
                </option>
              ))}
            </select>
          </div>
          {find && index < 0 && !data.has_more && (
            <p>No match in this result</p>
          )}
          {busy && panel!=="share" && (
            <p role="status">
              Loading results · {pool.length} of {total}{" "}
              <button onClick={cancel}>Cancel</button>
            </p>
          )}
          {error && panel!=="share" && (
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
                  {header("GP", "GP", "Games played")}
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
                              className="crest"
                              style={
                                {
                                  "--ink": accent(r.team_abbrs?.[0]),
                                } as CSSProperties
                              }
                            >
                              {badge}
                            </span>
                          )}{" "}
                          {name(r)}
                        </button>
                      </th>
                      <td>{r.sample.performances}</td>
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
