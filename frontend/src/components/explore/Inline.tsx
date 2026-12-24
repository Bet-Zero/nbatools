import FollowUp from "./FollowUp";
import { gameChanges } from "./refine";
import WideTable from "./WideTable";
import LogProgress from "./LogProgress";
import Icon from "./Icon";
import Art from "./Art";
import usePresentation from "../../hooks/usePresentation";
import { Settings } from "../../hooks/preferences";
import { Fragment, useContext, type CSSProperties, useState } from "react";
import type { GameRequest, GameResult } from "../../api/search";
import { describeScope } from "../../lib/search";
import Chart from "./Chart";
import Columns from "./Columns";
import { useIdentities, identify } from "../builder/inputs";
import IdentityInput from "../builder/IdentityInput";
import QueryBar from "../QueryBar";
import Share from "./Share";
import { GameLog } from "./Games";
import useGameLogs from "./useGameLogs";
import { definitionText } from "../../lib/definitionText";
import { logMetric } from "./logs";
import { gap, splitColumns } from "./boardColumns";
import { MeasurePicker, SplitBasis } from "./SplitMeasures";
import FormatMenu from "./FormatMenu";
import {
  families,
  participant,
  splitGap,
  venueFilter,
  display,
  splitConstraints,
  splitDimension,
  splitInfo,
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
  const club = q.subject === "team";
  const dimension = splitDimension(q);
  const [subject, setSubject] = useState(
    String(club ? q.team_ids![0] : q.player_ids![0]),
  );
  const [partner, setPartner] = useState(
    String(q.split_by_player || participant(q)?.player_id),
  );
  const [state, setState] = useState(
    q.split_by_player ? "both" : participant(q)?.state || "with",
  );
  const [error, fail] = useState("");
  const { names } = useIdentities(q);
  function confirm() {
    const a = identify(subject, club ? names?.teams : names?.players);
    if (dimension) {
      if (a?.length !== 1 || !a[0])
        return fail("Choose one subject by full name or ID.");
      apply({ ...q, ...(club ? { team_ids: a } : { player_ids: a }) });
      return;
    }
    const b = identify(partner, names?.players);
    if (
      a?.length !== 1 ||
      b?.length !== 1 ||
      !a[0] ||
      !b[0] ||
      (!club && a[0] === b[0])
    )
      return fail(
        club
          ? "Choose a team and player by full name or ID."
          : "Choose two distinct players by full name or ID.",
      );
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
      ...(club ? { team_ids: a } : { player_ids: a }),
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
      <MeasurePicker q={q} change={change} />
      {dimension ? (
        <label>
          Split by
          <select
            value={dimension}
            onChange={(e) =>
              change({
                ...q,
                group_by: [
                  club ? "team" : "player",
                  e.target.value as "venue" | "outcome" | "role",
                ],
              })
            }
          >
            <option value="venue">Venue</option>
            <option value="outcome">Outcome</option>
            {!club && <option value="role">Role</option>}
          </select>
        </label>
      ) : (
        <label>
          Participation
          <select
            aria-label="Participation"
            value={state}
            onChange={(e) => setState(e.target.value)}
          >
            <option value="with">With</option>
            <option value="without">Without</option>
            <option value="both">With and without</option>
          </select>
        </label>
      )}
      <details>
        <summary>
          {dimension
            ? club
              ? "Change team"
              : "Change player"
            : club
              ? "Change team or player"
              : "Change players"}
        </summary>
        <IdentityInput
          single
          label={club ? "Team" : "Player"}
          text={subject}
          setText={setSubject}
          names={club ? names?.teams : names?.players}
        />
        {!dimension && (
          <IdentityInput
            single
            label="Other player"
            text={partner}
            setText={setPartner}
            names={names?.players}
          />
        )}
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
      {(result.request.start_date || result.request.end_date) && (
        <>
          <label>
            From date
            <input
              type="date"
              value={q.start_date ?? ""}
              max={q.end_date ?? undefined}
              onChange={(e) =>
                change({ ...q, start_date: e.target.value || null })
              }
            />
          </label>
          <label>
            Through date
            <input
              type="date"
              value={q.end_date ?? ""}
              min={q.start_date ?? undefined}
              onChange={(e) =>
                change({ ...q, end_date: e.target.value || null })
              }
            />
          </label>
        </>
      )}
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
  const multi = requested.length > 1;
  const primary = requested[0];
  const sample = rows.reduce((n, item) => n + item.row.sample.performances, 0);
  const hero = rows[0].row,
    unit = primary.title;
  const team = hero.team_abbrs?.join(" · ");
  const record = q.calculation === "record";
  const axis = record ? "win_pct" : metric;
  const total = q.calculation === "total";
  const formatScale = (n: number) => (total ? String(n) : display(n, axis));
  const scope = q.season.replace("-", "–") + " " + q.season_type.toLowerCase();
  const delta = result.differences?.[primary.key];
  const dimension = splitDimension(q);
  const dual =
    !!dimension ||
    !!q.split_by_player ||
    card === "Comparison" ||
    card === "Context";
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
            {rows.slice(0, dual ? rows.length : 1).map(({ row, label }) => (
              <div
                key={label}
                className={
                  "heroValue" +
                  (primary.show(row).length > 5 ? " wideValue" : "")
                }
              >
                {multi ? (
                  <div className="measureList" data-count={requested.length}>
                    {requested.map((c) => (
                      <span key={c.key} title={c.description}>
                        <strong
                          data-wide={c.show(row).length > 6 ? true : undefined}
                        >
                          {c.show(row)}
                        </strong>{" "}
                        {c.title}
                      </span>
                    ))}
                  </div>
                ) : (
                  <>
                    <strong>{primary.show(row)}</strong> {unit}{" "}
                  </>
                )}
                {dual && (
                  <small>
                    {label} · {count(row.sample.performances)}
                    {record && " · " + display(row.value, "win_pct") + " wins"}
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
              Common scale {formatScale(min)} to {formatScale(max)}{" "}
              {record ? "Win %" : unit}
            </p>
          )}
          {dual &&
            rows.length === 2 &&
            (multi || total ? (
              <p>
                {rows[0].label} minus {rows[1].label} ·{" "}
                {requested
                  .map(
                    (c) => c.title + " " + gap(c, result.differences?.[c.key]),
                  )
                  .join(" · ")}
              </p>
            ) : (
              delta != null && <p>{splitGap(delta, axis, rows)}</p>
            ))}
          {!dimension && rows.length === 1 && (
            <p className="note">
              No qualifying{" "}
              {rows[0].label.startsWith("With ")
                ? "games without"
                : "games with"}{" "}
              {name}.
            </p>
          )}
          {dimension ? (
            <p>
              {player} · {count(sample)} by {dimension} during the {scope}.
            </p>
          ) : q.split_by_player && rows.length === 2 ? (
            <p>
              {player} · {count(rows[0].row.sample.performances)}{" "}
              {rows[0].label.toLowerCase().split(" ")[0]} {name} and{" "}
              {count(rows[1].row.sample.performances)}{" "}
              {rows[1].label.toLowerCase().split(" ")[0]} him during the {scope}
              .
            </p>
          ) : (
            <p>
              {multi ? (
                player + " ·"
              ) : (
                <>
                  {player}{" "}
                  {record
                    ? "went"
                    : total
                      ? "totaled"
                      : q.calculation === "rate"
                        ? "posted"
                        : "averaged"}{" "}
                  <b>
                    {primary.show(hero)}{" "}
                    {record
                      ? "(" + display(hero.value, "win_pct") + ")"
                      : total
                        ? unit.replace(/^Total /, "")
                        : unit}
                  </b>{" "}
                  in
                </>
              )}{" "}
              {count(hero.sample.performances)}{" "}
              {q.split_by_player
                ? rows[0].label.toLowerCase().split(" ")[0]
                : selected}{" "}
              {name} during the {scope}.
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
          <footer>
            <small>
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
            <h3>
              {dimension ? "By " + dimension : "With and without " + last}
            </h3>
            <small>{count(sample)}</small>
          </div>
          <WideTable owner={result} label="splits">
            <table className="splitTable">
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
              {!dimension && (
                <p>
                  With means an appearance for the same team. Without includes
                  games outside roster overlap. Neither proves injury or shared
                  minutes.
                </p>
              )}
              {rows.map(({ label, row }) => (
                <p key={label}>
                  <b>
                    {label} · {count(row.sample.performances)}
                  </b>
                  <SplitBasis q={q} row={row} columns={requested} />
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
              source={gameSource}
              refresh={refresh}
              reveal={(item) => expand(item)}
            />
          )}
          {extra === "Follow up" && (
            <FollowUp
              changes={(text) => gameChanges(q, text)}
              placeholder="Wins only"
              examples={[
                "In wins",
                "In losses",
                "Assists instead",
                ...(q.start_date || q.end_date ? [] : ["Compare last year"]),
              ]}
              apply={apply}
              edit={() => menu("quick")}
            />
          )}
        </div>
      </div>
    </div>
  );
}
