import { shortDate } from "./gameScope";
import type { SearchStep } from "../../hooks/useSearch";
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
import AnswerQuestion from "./AnswerQuestion";
import Share from "./Share";
import { GameLog } from "./Games";
import useGameLogs from "./useGameLogs";
import { logMetric } from "./logs";
import { keepUnits, routineNote } from "./lineStory";
import { planSplit } from "./presentation";
import { SplitBasis } from "./SplitMeasures";
import FormatMenu from "./FormatMenu";
import { sampleCount, splitExport } from "./split";
import "./inline.css";

type Props = {
  refresh: () => void;
  manage?: React.ReactNode;
  wording: string;
  english?: string;
  bookmarked: boolean;
  ask: (query: string) => void;
  steps: SearchStep[];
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
  const q = result.request;
  const [extra, toggle] = usePresentation(result, "extra", ""),
    [family, setFamily] = usePresentation(result, "family", "Compact"),
    [card, style] = usePresentation(result, "card", prefs.card);
  const plan = planSplit(result, family, prefs.mine);
  const {
    rows,
    title,
    last,
    outcome,
    name,
    constraints,
    requested,
    columns: cols,
    dimension,
  } = plan;
  const structured = q.analysis || constraints;
  const [panel, setPanel] = useState("");
  const gameSource = useGameLogs(
    result,
    family === "Compact" ? undefined : cols.map((c) => c.metric),
  );
  const { logs, expand, view: setView } = gameSource;
  const sample = rows.reduce((n, item) => n + item.row.sample.performances, 0);
  const team = sampleTeam(plan.primary);
  const teamName = result.identities?.teams.find(
    (t) => team && t.abbr === team,
  )?.name;
  const subject = plan.player || "the selected player";
  const count = (n: number) => sampleCount(n, outcome);
  function menu(value: string) {
    setPanel(panel === value ? "" : value);
  }
  return (
    <div className="explore" style={{ "--ink": accent(team) } as CSSProperties}>
      <AnswerQuestion
        title={title}
        english={english ?? (structured ? undefined : wording)}
        request={q}
        editing={panel === "question"}
        change={() => menu("question")}
        quick={() => menu("quick")}
        edit={() => edit()}
        back={back}
        ask={ask}
      />
      {panel === "quick" && (
        <QuickSplit
          result={result}
          apply={apply}
          edit={edit}
          cancel={() => menu("")}
        />
      )}
      <div className="layout">
        <article className={"answerCard splitCard " + card} data-team={team}>
          <SplitHeadline plan={plan} card={card} />
          {!dimension &&
            rows.length === 1 &&
            (q.split_by_player || result.counterpart) && (
              <p className="note">
                No qualifying {outcome}{" "}
                {rows[0].label.startsWith("With ") ? "without" : "with"} {name}.
              </p>
            )}
          {constraints && <p className="note">{keepUnits(constraints)}</p>}
          {plan.notes.map((note) => (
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
              {(card !== "Classic" || plan.purpose !== "single") && (
                <span className="cardScope">{plan.competition}</span>
              )}
              {q.start_date || q.end_date ? "Data through" : "Through"}{" "}
              {shortDate(result.cutoff)}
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
              split={plan}
              selfContainedCard
              close={() => menu("share")}
              data={splitExport(result, rows, plan.label)}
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
                rows: rows.map((item) => [
                  plan.label(item),
                  String(item.row.sample.performances),
                  ...cols.map((c) => c.show(item.row)),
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
            <FormatMenu
              steps={steps}
              close={() => menu("")}
              quick={() => menu("quick")}
              back={back}
              edit={() => edit()}
              manage={manage}
              style={style}
              summary={title}
              card={card}
              table={{ family, select: setFamily, mine: () => menu("mine") }}
            />
          )}
          {panel === "mine" && (
            <Columns
              initial={prefs.mine}
              featured={requested}
              record={q.calculation === "record"}
              apply={(mine) => {
                update({ mine });
                setFamily("Mine");
                menu("");
              }}
              cancel={() => menu("more")}
            />
          )}
        </article>
        <div className="evidence">
          <div className="spread">
            <h3>
              {dimension
                ? "By " + dimension
                : rows.length > 1
                  ? "With and without " + last
                  : rows[0].label}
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
                      <tr
                        data-context={plan.context.includes(item) || undefined}
                        onClick={() => expand(item, !log?.open)}
                      >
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
                            {plan.context.includes(item) && (
                              <small className="sampleContext">Context</small>
                            )}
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
                            {(log.games || log.partial) && (
                              <GameLog
                                columns={gameSource.columns}
                                view={log.view}
                                onView={(view) => setView(label, view)}
                                games={log.games ?? log.partial!}
                                continuation={gameSource.continuation(item)}
                                metric={logMetric(item.result)}
                                result={item.result}
                                hide={() => expand(item, false)}
                              />
                            )}
                            {!log.games &&
                              (!log.partial ||
                                log.error ||
                                gameSource.pending.includes(label)) && (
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
          {plan.contextNotes.map((note) => (
            <p className="note" key={note}>
              {note}
            </p>
          ))}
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
                {[...new Set(rows.flatMap((x) => x.result.notes))]
                  .filter(routineNote)
                  .map((n) => (
                    <p key={n}>{n}</p>
                  ))}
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
              plan={plan}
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
