import AnswerCard from "./AnswerCard";
import { SubjectLog } from "./StudyLog";
import { splitTableColumns } from "./boardColumns";
import { tableReadings } from "./answerTable";
import GameHint from "./GameHint";
import { cutoffLabel } from "./gameScope";
import type { SearchStep } from "../../hooks/useSearch";
import CoverageNote from "./CoverageNote";
import { gamePrompts } from "./prompts";
import QuickSplit from "./QuickSplit";
import FollowUp from "./FollowUp";
import { sampleTeam } from "./artwork";
import { gameChanges } from "./refine";
import WideTable from "./WideTable";
import ExpandableLog from "./ExpandableLog";
import Icon from "./Icon";
import SplitHeadline from "./SplitHeadline";
import usePresentation from "../../hooks/usePresentation";
import { Settings } from "../../hooks/preferences";
import {
  Fragment,
  useContext,
  useMemo,
  type CSSProperties,
  useId,
  useRef,
  useState,
} from "react";
import type { GameRequest, GameResult } from "../../api/search";
import { describeScope } from "../../lib/search";
import Chart from "./Chart";
import Columns from "./Columns";
import AnswerQuestion from "./AnswerQuestion";
import Share from "./Share";
import useGameLogs from "./useGameLogs";
import { cardText } from "./cardText";
import { routineNote } from "./answerNotes";
import { planSplit, type SplitPlan } from "./presentation";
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
  prepared?: SplitPlan;
  apply: (request: GameRequest) => void;
  save: () => void;
  edit: (draft?: GameRequest) => void;
  back?: () => void;
};

export default function Inline({
  refresh,
  manage,
  result,
  prepared,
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
  const plan = useMemo(
    () => (prepared?.answer.source === result ? prepared : planSplit(result)),
    [result, prepared],
  );
  const { rows, title, last, outcome, name, requested, dimension, initial } =
    plan;
  const cols = splitTableColumns(result, requested, family, prefs.mine);
  const projected = tableReadings(plan.answer, cols);
  const scoped = plan.direct || plan.answer.comparison === "dimension";
  const [panel, setPanel] = useState("");
  const [showStats, setStats] = usePresentation(result, "fullLine", false);
  const gameSource = useGameLogs(
    result,
    family === "Compact" ? undefined : cols.map((c) => c.metric),
    initial,
  );
  const { logs, expand } = gameSource;
  const toggles = useRef(new Map<string, HTMLButtonElement>());
  const splitId = useId();
  const [chartSource, setChartSource] = useState<{
    label: string;
    button: HTMLButtonElement;
  }>();
  function visit(button?: HTMLButtonElement) {
    requestAnimationFrame(() => {
      if (!button?.isConnected) return;
      button.focus({ preventScroll: true });
      button.scrollIntoView?.({ block: "center", inline: "nearest" });
    });
  }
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
        actions={{
          save,
          bookmarked,
          sharing: panel === "share",
          expanded: panel === "more",
          share: () => menu("share"),
          more: () => menu("more"),
        }}
        title={
          plan.unlisted && english
            ? english
            : !english && plan.answer.comparisonText
              ? plan.answer.comparisonText.caption
              : title
        }
        english={english}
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
        <AnswerCard
          result={result}
          className={"answerCard " + (plan.direct ? "" : "splitCard ") + card}
          data-team={team}
        >
          <SplitHeadline plan={plan} card={card} />
          {!plan.direct &&
            plan.notes.map((note) => (
              <p className="note" key={note}>
                {cardText(note)}
              </p>
            ))}
          {result.excluded ? (
            <p>
              {result.excluded} excluded or unresolved. Verified games shown.
            </p>
          ) : null}
          <CoverageNote result={result} />
          <footer>
            {!scoped && (card !== "Classic" || plan.purpose !== "single") && (
              <small className="cardScope">{cardText(plan.competition)}</small>
            )}
          </footer>
          {panel === "share" && (
            <Share
              result={result}
              wording={wording}
              english={english}
              label={initial ? "Stat line" : "Split summary"}
              facts={plan.answer}
              split={plan}
              selfContainedCard
              close={() => menu("share")}
              data={splitExport(result, rows, plan.label)}
              grid={{
                columns: [
                  {
                    name: initial ? "Sample" : "Split",
                    fixed: true,
                    identity: true,
                  },
                  { name: "GP", fixed: true },
                  ...projected.columns,
                ],
                rows: rows.map((item) => [
                  plan.label(item),
                  String(item.row.sample.performances),
                  ...projected.values(item.row),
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
        </AnswerCard>
        <div className="evidence">
          {initial ? (
            <SubjectLog
              item={initial}
              source={gameSource}
              refresh={refresh}
              open={showStats}
              show={() => setStats(!showStats)}
            />
          ) : (
            <div className="spread">
              <div>
                <h3>
                  {dimension
                    ? "By " + dimension
                    : rows.length > 1
                      ? "With and without " + last
                      : plan.unlisted
                        ? "Qualifying games"
                        : rows[0].label}
                </h3>
                <GameHint answer={plan.answer} target="split" />
              </div>
              <small>{count(sample)}</small>
            </div>
          )}
          {(!initial || showStats) && (
            <WideTable owner={result} label={initial ? "stat line" : "splits"}>
              <table
                className="splitTable"
                data-compact={cols.length === 3}
                data-dimension={
                  plan.answer.comparison === "dimension" || undefined
                }
              >
                <thead>
                  <tr>
                    <th>{initial ? "Sample" : "Split"}</th>
                    <th scope="col">
                      <button aria-description="Games played in this sample">
                        GP
                      </button>
                    </th>
                    {cols.map((c, i) => (
                      <th
                        key={c.key}
                        data-log-stat={
                          c.basis === "average" ||
                          c.basis === "total" ||
                          c.basis === "fraction"
                            ? c.metric
                            : undefined
                        }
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
                  {rows.map((item, index) => {
                    const logId = splitId + "-" + index;
                    const { row, label } = item,
                      log = logs[label];
                    return (
                      <Fragment key={label}>
                        <tr
                          data-open={log?.open || undefined}
                          data-context={
                            plan.context.includes(item) || undefined
                          }
                          onClick={
                            initial ? undefined : () => expand(item, !log?.open)
                          }
                        >
                          <th>
                            {initial ? (
                              label
                            ) : (
                              <button
                                ref={(button) => {
                                  if (button)
                                    toggles.current.set(label, button);
                                  else toggles.current.delete(label);
                                }}
                                aria-expanded={!!log?.open}
                                aria-controls={log ? logId : undefined}
                                aria-description={
                                  (log?.open ? "Hide" : "Show") +
                                  " game log for " +
                                  (row.player_name ||
                                    row.team_name ||
                                    subject) +
                                  " · " +
                                  label
                                }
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
                                  <small className="sampleContext">
                                    Comparison
                                  </small>
                                )}
                              </button>
                            )}
                          </th>
                          <td>{row.sample.performances}</td>
                          {cols.map((c, i) => {
                            const { text, detail } = projected.cell(row, c);
                            return (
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
                                {text}
                                {detail && (
                                  <small className="shotVolume">{detail}</small>
                                )}
                              </td>
                            );
                          })}
                        </tr>
                        {!initial && log && (
                          <tr id={logId} hidden={!log.open}>
                            <td colSpan={cols.length + 2} className="inset">
                              <ExpandableLog
                                backToChart={
                                  extra === "Show chart" &&
                                  chartSource?.label === label
                                    ? () => visit(chartSource.button)
                                    : undefined
                                }
                                heading={[
                                  row.player_name ||
                                    row.team_name ||
                                    plan.player,
                                  label,
                                ]
                                  .filter(Boolean)
                                  .join(" · ")}
                                item={item}
                                source={gameSource}
                                refresh={refresh}
                                trigger={() => toggles.current.get(label)}
                              />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </WideTable>
          )}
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
                onClick={() => {
                  setChartSource(undefined);
                  toggle(extra === v ? "" : v);
                }}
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
              {plan.gap && q.calculation !== "total" && (
                <p>
                  The difference uses unrounded{" "}
                  {plan.gap.rate ? "rates" : "values"} from the two samples. The
                  numbers on the card are rounded for display.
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
                {[
                  ...new Set(
                    rows.flatMap((x) =>
                      x.result.notes.filter((n) => routineNote(n, x.result)),
                    ),
                  ),
                ].map((n) => (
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
                  {cutoffLabel(result)} · Data version {result.generation}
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
              reveal={
                initial
                  ? undefined
                  : (item, button) => {
                      setChartSource({ label: item.label, button });
                      expand(item);
                      visit(toggles.current.get(item.label));
                    }
              }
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
