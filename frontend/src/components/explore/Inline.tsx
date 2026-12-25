import CoverageNote from "./CoverageNote";
import { gamePrompts } from "./prompts";
import QuickSplit from "./QuickSplit";
import FollowUp from "./FollowUp";
import { sampleTeam } from "./artwork";
import { gameChanges } from "./refine";
import WideTable from "./WideTable";
import LogProgress from "./LogProgress";
import Icon from "./Icon";
import SplitHeadline from "./SplitHeadline";
import usePresentation from "../../hooks/usePresentation";
import { Settings } from "../../hooks/preferences";
import { Fragment, useContext, type CSSProperties, useState } from "react";
import type { GameRequest, GameResult } from "../../api/search";
import { describeScope } from "../../lib/search";
import Chart from "./Chart";
import Columns from "./Columns";
import QueryBar from "../QueryBar";
import Share from "./Share";
import { GameLog } from "./Games";
import useGameLogs from "./useGameLogs";
import { definitionText } from "../../lib/definitionText";
import { logMetric } from "./logs";
import { splitColumns } from "./boardColumns";
import { SplitBasis } from "./SplitMeasures";
import FormatMenu from "./FormatMenu";
import {
  families,
  splitConstraints,
  splitDimension,
  competition,
  sampleCount,
  splitInfo,
  splitExport,
} from "./split";
import "./inline.css";

type Props = {
  refresh: () => void;
  manage?: React.ReactNode;
  wording: string;
  english?: string;
  bookmarked: boolean;
  ask: (query: string) => void;
  steps: { title: string; go: () => void }[];
  result: GameResult;
  apply: (request: GameRequest) => void;
  save: () => void;
  edit: (draft?: GameRequest) => void;
  back?: () => void;
};

export default function Inline({
  refresh,
  manage,
  result,
  apply,
  save,
  edit,
  back,
  ask,
  english,
  wording,
  steps,
  bookmarked,
}: Props) {
  const { prefs, update, accent } = useContext(Settings);
  const q = result.request,
    info = splitInfo(result);
  const { rows, title, last, outcome, name } = info;
  const [extra, toggle] = usePresentation(result, "extra", ""),
    [family, setFamily] = usePresentation(result, "family", "Compact"),
    [chosen, style] = usePresentation(result, "card", prefs.card);
  const card = chosen === "Comparison" && rows.length < 2 ? "Classic" : chosen;
  const constraints = splitConstraints(result);
  const structured = q.analysis || constraints;
  const [draft, write] = useState(
    english ?? (structured ? definitionText(q) : wording),
  );
  const [panel, setPanel] = useState("");
  const { requested, columns: cols } = splitColumns(result, family, prefs.mine);
  const gameSource = useGameLogs(
    result,
    family === "Compact" ? undefined : cols.map((c) => c.metric),
  );
  const { logs, expand, view: setView } = gameSource;
  const sample = rows.reduce((n, item) => n + item.row.sample.performances, 0);
  const team = sampleTeam(rows);
  const dimension = splitDimension(q);
  const teamName = result.identities?.teams.find(
    (t) => team && t.abbr === team,
  )?.name;
  const subject = info.player || "the selected player";
  const count = (n: number) => sampleCount(n, outcome);
  function menu(value: string) {
    setPanel(panel === value ? "" : value);
  }
  return (
    <div className="explore" style={{ "--ink": accent(team) } as CSSProperties}>
      {panel === "question" ? (
        <div>
          <QueryBar
            value={draft}
            onChange={write}
            onSubmit={ask}
            actionLabel="Search"
            disabled={false}
          />
          <button onClick={() => menu("")}>Cancel</button>
        </div>
      ) : (
        <div className="askLine">
          {back && (
            <button aria-label="Previous answer" onClick={back}>
              <Icon name="back" />
            </button>
          )}
          {!back && <Icon name="search" size={18} />}
          <button className="wording" onClick={() => menu("question")}>
            {title}
          </button>
          <button aria-label="Quick edit" onClick={() => menu("quick")}>
            <Icon name="edit" />
          </button>
        </div>
      )}
      {panel === "quick" && (
        <QuickSplit
          result={result}
          apply={apply}
          edit={edit}
          cancel={() => menu("")}
        />
      )}
      {panel === "question" && (
        <p>
          {describeScope(q, result.identities)}{" "}
          <button onClick={() => edit()}>Edit search</button>
        </p>
      )}
      <div className="layout">
        <article className={"answerCard splitCard " + card} data-team={team}>
          <SplitHeadline info={info} columns={requested} card={card} />
          {!dimension && rows.length === 1 && (
            <p className="note">
              No qualifying{" "}
              {rows[0].label.startsWith("With ")
                ? "games without"
                : "games with"}{" "}
              {name}.
            </p>
          )}
          {constraints && <p className="note">{constraints}</p>}
          {Array.from(
            new Set(
              rows.flatMap((x) =>
                x.result.notes.filter(
                  (note) => note !== "Regular season by default.",
                ),
              ),
            ),
          ).map((note) => (
            <p className="note" key={note}>
              {note}
            </p>
          ))}
          {result.excluded ? (
            <p>
              {result.excluded} excluded or unresolved. Verified games shown.
            </p>
          ) : null}
          <CoverageNote result={result} />
          <footer>
            <small>
              {card !== "Classic" && (
                <span className="cardScope">{competition(q)}</span>
              )}
              {q.start_date || q.end_date ? "Data through" : "Through"}{" "}
              {result.cutoff}
            </small>
            <button
              aria-label="Save query"
              aria-pressed={bookmarked}
              onClick={save}
            >
              <Icon name="bookmark" filled={bookmarked} />
            </button>
            <button aria-label="Share" onClick={() => menu("share")}>
              <Icon name="share" />
            </button>
            <button aria-label="More options" onClick={() => menu("more")}>
              <Icon name="more" />
            </button>
          </footer>
          {panel === "share" && (
            <Share
              result={result}
              wording={wording}
              english={english ?? (structured ? undefined : wording)}
              label="Split summary"
              close={() => menu("share")}
              data={splitExport(result, rows)}
              grid={{
                columns: [
                  { name: "Split", fixed: true },
                  { name: "GP", fixed: true },
                  ...cols.map((c, i) => ({
                    name: c.title,
                    metric: c.metric,
                    featured: !i,
                  })),
                ],
                rows: rows.map(({ row, label }) => [
                  label,
                  String(row.sample.performances),
                  ...cols.map((c) => c.show(row)),
                ]),
              }}
              logs={{
                samples: rows,
                source: gameSource,
                refresh,
              }}
            />
          )}
          {panel === "more" && (
            <section className="subpanel">
              <FormatMenu
                card={chosen}
                style={style}
                family={family}
                select={setFamily}
                mine={() => menu("mine")}
                canCompare={rows.length >= 2}
              />
              <button onClick={() => edit()}>Guided search</button>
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
          {panel === "mine" && (
            <section className="subpanel">
              <Columns
                initial={prefs.mine}
                options={[...new Set(Object.values(families).flat())]}
                apply={(mine) => {
                  update({ mine });
                  setFamily("Mine");
                  menu("");
                }}
                cancel={() => menu("more")}
              />
            </section>
          )}
        </article>
        <div className="evidence">
          <div className="spread">
            <h3>
              {dimension ? "By " + dimension : "With and without " + last}
            </h3>
            <small>{count(sample)}</small>
          </div>
          <WideTable owner={result} label="splits">
            <table className="splitTable" data-compact={cols.length === 3}>
              <thead>
                <tr>
                  <th>Split</th>
                  <th scope="col">
                    <button aria-description="Games played in this split">
                      GP
                    </button>
                  </th>
                  {cols.map((c, i) => (
                    <th
                      key={c.key}
                      scope="col"
                      className={
                        !i
                          ? "featured"
                          : i < requested.length
                            ? "requested"
                            : ""
                      }
                    >
                      <button aria-description={c.description}>
                        {c.title}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((item) => {
                  const { row, label } = item,
                    log = logs[label];
                  return (
                    <Fragment key={label}>
                      <tr onClick={() => expand(item, !log?.open)}>
                        <th>
                          <button
                            aria-expanded={!!log?.open}
                            onClick={(e) => {
                              e.stopPropagation();
                              expand(item, !log?.open);
                            }}
                          >
                            {label}{" "}
                            <span>
                              <Icon
                                size={15}
                                name={log?.open ? "up" : "down"}
                              />
                            </span>
                          </button>
                        </th>
                        <td>{row.sample.performances}</td>
                        {cols.map((c, i) => (
                          <td
                            key={c.key}
                            className={
                              !i
                                ? "featured"
                                : i < requested.length
                                  ? "requested"
                                  : ""
                            }
                          >
                            {c.show(row)}
                          </td>
                        ))}
                      </tr>
                      {log && (
                        <tr hidden={!log.open}>
                          <td colSpan={cols.length + 2} className="inset">
                            {log.games ? (
                              <GameLog
                                columns={gameSource.columns}
                                view={log.view}
                                onView={(view) => setView(label, view)}
                                games={log.games}
                                metric={logMetric(item.result)}
                                result={item.result}
                                hide={() => expand(item, false)}
                              />
                            ) : (
                              <LogProgress
                                source={gameSource}
                                item={item}
                                refresh={refresh}
                              />
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </WideTable>
          <nav className="spread">
            {["Show chart", "What counted?", "Follow up"].map((v, i) => (
              <button
                key={v}
                data-follow={v === "Follow up" || undefined}
                aria-expanded={extra === v}
                onClick={() => toggle(extra === v ? "" : v)}
              >
                <Icon
                  name={i === 0 ? "chart" : i === 1 ? "info" : "follow"}
                  size={16}
                />{" "}
                {extra === v && !i ? "Hide chart" : v}
              </button>
            ))}
          </nav>
          {extra === "What counted?" && (
            <section className="sampleNotes">
              <p>
                {title.replace("w/o ", "without ")} · {q.season_type}.
              </p>
              {q.subject !== "team" && (
                <p>
                  Only {subject}’s appearances
                  {teamName ? " for the " + teamName : ""} count.
                </p>
              )}
              {!dimension && (
                <p>
                  “With” means {name} played for the same team in that game,
                  even if they played different minutes. “Without” includes
                  games outside their time as teammates and doesn’t imply an
                  injury.
                </p>
              )}
              <details>
                <summary>Calculation details</summary>
                <p>{describeScope(q, result.identities)}</p>
                {rows.map(({ label, row }) => (
                  <p key={label}>
                    <b>
                      {label} · {count(row.sample.performances)}
                    </b>
                    <SplitBasis q={q} row={row} columns={requested} />
                  </p>
                ))}
                <small>
                  Through {result.cutoff} · Data version {result.generation}
                </small>
              </details>
              <button type="button" onClick={() => menu("quick")}>
                Quick edit
              </button>
            </section>
          )}
          {extra === "Show chart" && (
            <Chart
              rows={rows}
              source={gameSource}
              refresh={refresh}
              reveal={(item) => expand(item)}
            />
          )}
          {extra === "Follow up" && (
            <FollowUp
              current={q}
              changes={(text) => gameChanges(q, text)}
              examples={gamePrompts(q)}
              close={() => toggle("")}
              apply={apply}
              edit={() => menu("quick")}
            />
          )}
        </div>
      </div>
    </div>
  );
}
