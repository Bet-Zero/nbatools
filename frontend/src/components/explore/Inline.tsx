import RetryButton from "../RetryButton";
import Icon from "./Icon";
import Art from "./Art";
import usePresentation from "../../hooks/usePresentation";
import { Settings } from "../../hooks/preferences";
import { Fragment, useContext, type CSSProperties, useState } from "react";
import type { GameRequest, GameResult, Metric } from "../../api/search";
import { describeScope } from "../../lib/search";
import Chart from "./Chart";
import Columns from "./Columns";
import { useIdentities, identify } from "../builder/inputs";
import IdentityInput from "../builder/IdentityInput";
import QueryBar from "../QueryBar";
import Share from "./Share";
import { GameLog } from "./Games";
import useGameLogs from "./useGameLogs";
import FormatMenu from "./FormatMenu";
import {
  families,
  participant,
  splitGap,
  venueFilter,
  display,
  labels,
  splitInfo,
  follow,
  withOutcome,
  resultFilter,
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
  edit: () => void;
  back?: () => void;
};

function Quick({
  result,
  apply,
  edit,
  cancel,
}: Pick<Props, "result" | "apply" | "edit"> & { cancel: () => void }) {
  const [q, change] = useState(result.request);
  const [subject, setSubject] = useState(String(q.player_ids![0]));
  const [partner, setPartner] = useState(
    String(q.split_by_player || participant(q)?.player_id),
  );
  const [state, setState] = useState(
    q.split_by_player ? "both" : participant(q)?.state || "with",
  );
  const [error, fail] = useState("");
  const { names } = useIdentities(q);
  function confirm() {
    const a = identify(subject, names?.players),
      b = identify(partner, names?.players);
    if (a?.length !== 1 || b?.length !== 1 || !a[0] || !b[0] || a[0] === b[0])
      return fail("Choose two distinct players by full name or ID.");
    const previous = participant(q);
    const presence = {
      ...previous,
      player_id: b[0],
      state: state as "with" | "without",
    };
    const steps =
      state === "both"
        ? q.steps.filter((s) => s !== previous)
        : previous
          ? q.steps.map((s) => (s === previous ? presence : s))
          : [...q.steps, presence];
    apply({
      ...q,
      player_ids: a,
      split_by_player: state === "both" ? b[0] : null,
      steps,
    });
  }
  return (
    <form
      className="subpanel"
      onSubmit={(e) => {
        e.preventDefault();
        confirm();
      }}
    >
      <h3>Quick edit</h3>
      <p>{describeScope(q, result.identities)}</p>
      <label>
        Measure
        <select
          aria-label="Measure"
          value={q.metric}
          onChange={(e) =>
            change({
              ...q,
              metric: e.target.value as Metric,
              calculation: e.target.value.endsWith("_pct") ? "rate" : "average",
            })
          }
        >
          {Object.keys(labels).map((k) => (
            <option value={k} key={k}>
              {labels[k]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Participation
        <select value={state} onChange={(e) => setState(e.target.value)}>
          <option value="with">With</option>
          <option value="without">Without</option>
          <option value="both">With and without</option>
        </select>
      </label>
      <details>
        <summary>Change players</summary>
        <IdentityInput
          single
          label="Player"
          text={subject}
          setText={setSubject}
          names={names?.players}
        />
        <IdentityInput
          single
          label="Other player"
          text={partner}
          setText={setPartner}
          names={names?.players}
        />
      </details>
      {error && <p role="alert">{error}</p>}
      <label>
        Outcome
        <select
          aria-label="Outcome"
          value={resultFilter(q) ?? ""}
          onChange={(e) => change(withOutcome(q, e.target.value))}
        >
          <option value="">All games</option>
          <option value="W">Wins</option>
          <option value="L">Losses</option>
        </select>
      </label>
      <label>
        Venue
        <select
          value={venueFilter(q) ?? ""}
          onChange={(e) => {
            const venue = e.target.value as "home" | "away" | "neutral";
            const without = q.steps.filter((s) => !("venue" in s));
            change({
              ...q,
              steps: !venue
                ? without
                : venueFilter(q)
                  ? q.steps.map((s) => ("venue" in s ? { venue } : s))
                  : [...q.steps, { venue }],
            });
          }}
        >
          <option value="">All venues</option>
          <option value="home">Home</option>
          <option value="away">Away</option>
          <option value="neutral">Neutral</option>
        </select>
      </label>
      <label>
        Season
        <input
          required
          pattern="[0-9]{4}-[0-9]{2}"
          value={q.season}
          onChange={(e) => change({ ...q, season: e.target.value })}
        />
      </label>
      <label>
        Competition
        <select
          aria-label="Competition"
          value={q.season_type}
          onChange={(e) =>
            change({
              ...q,
              season_type: e.target.value as GameRequest["season_type"],
            })
          }
        >
          <option>Regular Season</option>
          <option>Playoffs</option>
        </select>
      </label>
      <button type="submit">Update answer</button>
      <button type="button" onClick={edit}>
        Edit question in Guided
      </button>
      <button type="button" onClick={cancel}>
        Cancel
      </button>
    </form>
  );
}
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
    { metric } = q;
  const { rows, title, name, last, player, selected, outcome } =
    splitInfo(result);
  const [extra, toggle] = usePresentation(result, "extra", ""),
    [family, setFamily] = usePresentation(result, "family", "Compact"),
    [chosen, style] = usePresentation(result, "card", prefs.card);
  const card = chosen === "Comparison" && rows.length < 2 ? "Classic" : chosen;
  const [draft, write] = useState(wording);
  const [panel, setPanel] = useState(""),
    [text, type] = useState(""),
    [issue, setIssue] = useState("");
  const {
    logs,
    expand,
    pending,
    view: setView,
    stale,
    cancel,
  } = useGameLogs(result);
  function submit(raw: string) {
    const next = follow(q, raw);
    if (next) apply(next);
    else
      setIssue(
        "Choose a result, a measure or a participation side, or edit the full question.",
      );
  }
  const cols = [
    ...new Set([
      metric,
      ...(family === "Mine" ? prefs.mine : families[family]),
    ]),
  ];
  const sample = rows.reduce((n, item) => n + item.row.sample.performances, 0);
  const hero = rows[0].row,
    unit = labels[metric];
  const team = hero.team_abbrs?.join(" · ");
  const rate = q.calculation === "rate";
  const scope = q.season.replace("-", "–") + " " + q.season_type.toLowerCase();
  const delta = result.differences?.[metric];
  const dual =
    !!q.split_by_player || card === "Comparison" || card === "Context";
  const values = rows.map((x) => Number(x.row.value));
  const min = Math.min(0, ...values),
    max = Math.max(1, ...values);
  const count = (n: number) =>
    n +
    " " +
    (n === 1
      ? outcome.replace(/losses$/, "loss").replace(/(win|game)s$/, "$1")
      : outcome);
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
        <Quick
          result={result}
          apply={apply}
          edit={edit}
          cancel={() => menu("")}
        />
      )}
      {panel === "question" && (
        <p>
          {describeScope(q, result.identities)}{" "}
          <button onClick={edit}>Edit search</button>
        </p>
      )}
      <div className="layout">
        <article className={"answerCard " + card} data-team={team}>
          <div className="hero">
            <Art portrait person={hero.player_id} />
            <h2>
              <Art team={team} />
              {player}
            </h2>
            <h4>
              {selected} {name}
              {outcome !== "games" ? " · " + outcome : ""}
            </h4>
            {rows.slice(0, dual ? 2 : 1).map(({ row, label }) => (
              <div key={label} className="heroValue">
                <strong>{display(row.value, metric)}</strong> {unit}{" "}
                {dual && (
                  <small>
                    {label} · {count(row.sample.performances)}
                  </small>
                )}
                {card === "Comparison" && (
                  <span className="barTrack">
                    <span
                      style={{
                        marginLeft:
                          (100 * (Math.min(0, Number(row.value)) - min)) /
                            (max - min) +
                          "%",
                        width:
                          (100 * Math.abs(Number(row.value))) / (max - min) +
                          "%",
                      }}
                    />
                  </span>
                )}
              </div>
            ))}
          </div>
          {card === "Comparison" && (
            <p className="note">
              Common scale {display(min, metric)} to {display(max, metric)}{" "}
              {unit}
            </p>
          )}
          {dual && delta != null && <p>{splitGap(delta, metric, rows)}</p>}
          {rows.length === 1 && (
            <p className="note">
              No qualifying{" "}
              {rows[0].label.startsWith("With ")
                ? "games without"
                : "games with"}{" "}
              {name}.
            </p>
          )}
          <p>
            {player} {rate ? "posted" : "averaged"}{" "}
            <b>
              {display(hero.value, metric)} {unit}
            </b>{" "}
            in {count(hero.sample.performances)}{" "}
            {q.split_by_player
              ? rows[0].label.toLowerCase().split(" ")[0]
              : selected}{" "}
            {name} during the {scope}.
          </p>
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
          <footer>
            <small>Through {result.cutoff}</small>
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
              english={english ?? wording}
              label="Split summary"
              close={() => menu("share")}
              data={{
                ...result,
                counterpart: undefined,
                rows: rows.map(({ row, label, result: r }) => ({
                  ...row,
                  label,
                  sample_definition: r.request,
                  group: { ...row.group, split: label },
                })),
                group_count: rows.length,
                notes: [...new Set(rows.flatMap((x) => x.result.notes))],
              }}
              grid={{
                columns: [
                  { name: "Split", fixed: true },
                  { name: "GP", fixed: true },
                  ...cols.map((k) => ({
                    name: labels[k] || k.toUpperCase() + "/G",
                    featured: k === metric,
                  })),
                ],
                rows: rows.map(({ row, label }) => [
                  label,
                  String(row.sample.performances),
                  ...cols.map((k) =>
                    display(k === metric ? row.value : row.line?.[k], k),
                  ),
                ]),
              }}
              logs={{
                samples: rows,
                loaded: logs,
                load: (item) => expand(item, false, true),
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
                canCompare={rows.length === 2}
              />
              <button onClick={edit}>Guided search</button>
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
            <h3>With and without {last}</h3>
            <small>{count(sample)}</small>
          </div>
          <div className="pan">
            <table className="splitTable">
              <thead>
                <tr>
                  <th>Split</th>
                  <th>GP</th>
                  {cols.map((k) => (
                    <th key={k} className={k === metric ? "featured" : ""}>
                      {labels[k] || k.toUpperCase() + "/G"}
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
                        {cols.map((k) => (
                          <td
                            key={k}
                            className={k === metric ? "featured" : ""}
                          >
                            {display(
                              k === metric ? row.value : row.line?.[k],
                              k,
                            )}
                          </td>
                        ))}
                      </tr>
                      {log && (
                        <tr hidden={!log.open}>
                          <td colSpan={cols.length + 2} className="inset">
                            {log.games ? (
                              <GameLog
                                view={log.view}
                                onView={(view) => setView(label, view)}
                                games={log.games}
                                metric={metric}
                                result={item.result}
                                hide={() => expand(item, false)}
                              />
                            ) : stale ? (
                              <p role="alert">
                                The data changed.{" "}
                                <button onClick={refresh}>
                                  Run on latest data
                                </button>
                              </p>
                            ) : log.error || !pending.includes(label) ? (
                              <p role="alert">
                                {log.error || "Game loading was interrupted."}{" "}
                                <RetryButton
                                  until={log.retryAt}
                                  onClick={() => expand(item)}
                                />
                              </p>
                            ) : (
                              <p role="status">
                                Loading games…{" "}
                                <button onClick={() => cancel(label)}>
                                  Stop
                                </button>
                              </p>
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
          <nav className="spread">
            {["Show chart", "What counted?", "Follow up"].map((v, i) => (
              <button
                key={v}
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
            <div className="subpanel">
              <p>{describeScope(q, result.identities)}</p>
              <p>
                With means an appearance for the same team. Without includes
                games outside roster overlap. Neither proves injury or shared
                minutes.
              </p>
              {rows.map(({ label, row }) => (
                <p key={label}>
                  {label} ·{" "}
                  {rate ? (
                    <>
                      {row.sample.numerator ?? "—"} ÷{" "}
                      {row.sample.denominator ?? "—"} · {unit} across{" "}
                      {count(row.sample.performances)}
                    </>
                  ) : (
                    <>
                      {row.sample.total} {metric.toUpperCase()} ÷{" "}
                      {row.sample.performances} appearances
                    </>
                  )}
                </p>
              ))}
              <small>
                Through {result.cutoff} · {result.generation}
              </small>
            </div>
          )}
          {extra === "Show chart" && (
            <Chart
              rows={rows}
              logs={logs}
              load={(item, reveal) => expand(item, reveal, !reveal)}
            />
          )}
          {extra === "Follow up" && (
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
                  placeholder="Wins only"
                  onChange={(e) => type(e.target.value)}
                />
              </label>
              <button>Apply</button>
              {prefs.follow &&
                ["In wins", "In losses", "Assists instead", "Compare last year"]
                  .filter((v) => follow(q, v))
                  .map((v) => (
                    <button key={v} type="button" onClick={() => submit(v)}>
                      {v}
                    </button>
                  ))}
              {issue && <p role="alert">{issue}</p>}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
