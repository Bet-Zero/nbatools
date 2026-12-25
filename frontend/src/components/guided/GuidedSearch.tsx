import { useState, type ReactNode } from "react";
import type { ColumnId, GameRequest, Identity } from "../../api/search";
import { contexts } from "../../api/search";
import { budgetError, validRequest } from "../../lib/answerLink";
import { measureKeys, primary } from "../../lib/statLines";
import { newRequest } from "../../lib/search";
import { useIdentities } from "../builder/inputs";
import { Segments, SeasonChoice } from "../explore/Controls";
import { competitions } from "../explore/choices";
import { teammates } from "../explore/continuations";
import EntityPicker from "../explore/EntityPicker";
import Icon from "../explore/Icon";
import { supported } from "../explore/measureChanges";
import { titleFor, surname } from "../explore/split";
import {
  countChoices,
  describe,
  requestFor,
  start,
  type Choices,
  type Goal,
} from "./question";
import "./guided.css";

interface Props {
  initial?: Choices;
  busy: boolean;
  run: (q: GameRequest) => void;
  asText: (q: GameRequest) => void;
  cancel: () => void;
  advanced: (target: "game" | "study" | "pair" | GameRequest) => void;
  editing: boolean;
  onEdit: () => void;
}

const goals = [
  ["player", "A player’s stats", "Scoring with and without a teammate"],
  ["team", "A team’s record", "Record against a division"],
  ["leaders", "League leaders", "Top scorers with at least 20 games"],
] as const;
const starterStats: ColumnId[] = ["avg_pts", "avg_reb", "avg_ast"];
const results = [
  ["", "All results"],
  ["W", "Wins"],
  ["L", "Losses"],
] as const;

export default function GuidedSearch({
  initial,
  busy,
  run,
  asText,
  cancel,
  advanced,
  editing,
  onEdit,
}: Props) {
  const [drafts, save] = useState<Partial<Record<Goal, Choices>>>(
    initial ? { [initial.goal]: initial } : {},
  );
  const [goal, select] = useState(initial?.goal);
  const d = goal ? drafts[goal]! : undefined;
  const [panel, open] = useState<string>("");
  const [picked, keep] = useState<Identity[]>([]);
  const { names, retry } = useIdentities(
    d ?? newRequest(),
    !!d && (goal !== "leaders" || panel === "Opponent"),
  );
  function remember(person: Identity) {
    keep((prev) => [person, ...prev.filter((i) => i.id !== person.id)]);
  }
  function choose(next: Goal) {
    onEdit();
    const nextDraft = drafts[next] ?? start(next, d);
    save({ ...drafts, [next]: nextDraft });
    select(next);
    open(
      next === "leaders"
        ? "Stats"
        : nextDraft.subject === "team"
          ? "Team"
          : "Player",
    );
  }
  function change(changes: Partial<Choices>, next?: string) {
    if (!d) return;
    onEdit();
    save({ ...drafts, [d.goal]: { ...d, ...changes } });
    if (next !== undefined) open(next);
  }
  function row(label: string, value: string, body: ReactNode, key = label) {
    const expanded = panel === key;
    return (
      <div className="guideRow">
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => open(expanded ? "" : key)}
        >
          <span>{label}</span>
          <strong>{value}</strong>
          <Icon name={expanded ? "down" : "forward"} size={16} />
        </button>
        {expanded && <div className="rowEditor">{body}</div>}
      </div>
    );
  }
  if (!d)
    return (
      <div className="guided">
        <div className="guidePreview">
          <b>Start a question</b>
          <h3>What do you want to look up?</h3>
        </div>
        <div className="guideStart">
          {goals.map(([id, title, hint]) => (
            <button type="button" key={id} onClick={() => choose(id)}>
              <span>
                <Icon name={id} size={22} />
              </span>
              <div>
                <strong>{title}</strong>
                <small>{hint}</small>
              </div>
              <Icon name="forward" size={17} />
            </button>
          ))}
        </div>
        <details className="guideAdvanced">
          <summary>
            Advanced research <Icon name="down" size={15} />
          </summary>
          <button type="button" onClick={() => advanced("game")}>
            Game builder <Icon name="forward" size={15} />
          </button>
          <button type="button" onClick={() => advanced("pair")}>
            Team matchups <Icon name="forward" size={15} />
          </button>
          <button type="button" onClick={() => advanced("study")}>
            Compare &amp; calculate <Icon name="forward" size={15} />
          </button>
        </details>
      </div>
    );

  const { who, partner, opponent, sentence, teammate } = describe(
    d,
    names,
    picked,
  );
  const team = d.subject === "team",
    rank = goal === "leaders";
  const kind = team ? "Team" : "Player";
  const pair = who && names ? teammates(names, who) : [];
  const mates =
    names?.players.filter((i) =>
      i.clubs?.some((c) => (team ? who?.abbr === c : who?.clubs?.includes(c))),
    ) ?? [];
  const q = requestFor(d);
  const error =
    q &&
    (!validRequest(q)
      ? "Check this combination of stats and filters."
      : budgetError({ request: q }));
  const stats = d.measures;
  const otherStats = measureKeys.filter((k) => {
    const { metric, calculation } = primary(k);
    return (
      !starterStats.includes(k) &&
      (team || k !== "win_pct") &&
      supported(d, metric, calculation)
    );
  });
  const pickedStats = stats.map(titleFor).join(" · ");
  function statButton(k: ColumnId) {
    const pressed = stats.includes(k);
    return (
      <button
        type="button"
        key={k}
        aria-pressed={pressed}
        disabled={!pressed && stats.length >= 20}
        onClick={() =>
          change({
            record: false,
            measures: pressed ? stats.filter((i) => i !== k) : [...stats, k],
          })
        }
      >
        {titleFor(k)}
      </button>
    );
  }
  const last = d.last;
  const count = countChoices(d);
  return (
    <form
      className="guided sheetFlow"
      aria-label="Guided search"
      onSubmit={(e) => {
        e.preventDefault();
        if (q && !error && !busy) run(q);
      }}
    >
      <div className="guidePreview">
        <b>Your question</b>
        <h3 aria-live="polite">{sentence}</h3>
        <button
          type="button"
          aria-expanded={panel === "Season"}
          onClick={() => open(panel === "Season" ? "" : "Season")}
        >
          {d.season_type === "Playoffs" ? "Playoffs" : "Regular season"}{" "}
          <span>
            Season <Icon name="down" size={14} />
          </span>
        </button>
        {panel === "Season" && (
          <div className="rowEditor">
            <SeasonChoice
              initial={initial?.season ?? newRequest().season}
              value={d.season}
              onPick={(season) => change({ season })}
            />
            <Segments
              label="Competition"
              value={d.season_type}
              choices={competitions}
              onPick={(season_type) => change({ season_type })}
            />
          </div>
        )}
      </div>
      {!editing && (
        <Segments
          label="Question about"
          hideLabel
          choices={
            [
              ["player", "Player"],
              ["team", "Team"],
              ["leaders", "Leaders"],
            ] as const
          }
          value={goal}
          onPick={choose}
        />
      )}
      {rank
        ? row(
            "Rank",
            (team ? "Teams" : "Players") +
              (d.rank === "asc" ? " · Lowest first" : ""),
            <>
              <Segments
                label="Rank"
                hideLabel
                value={d.subject}
                choices={
                  [
                    ["player", "Players"],
                    ["team", "Teams"],
                  ] as const
                }
                onPick={(subject) =>
                  change({
                    subject,
                    measures: stats.filter((k) => {
                      const { metric, calculation } = primary(k);
                      return (
                        supported({ subject }, metric, calculation) &&
                        (subject === "team" || k !== "win_pct")
                      );
                    }),
                  })
                }
              />
              <Segments
                label="Order"
                hideLabel
                value={d.rank}
                choices={
                  [
                    ["desc", "Highest first"],
                    ["asc", "Lowest first"],
                  ] as const
                }
                onPick={(rank) => change({ rank })}
              />
            </>,
          )
        : row(
            kind,
            who?.name ?? "Choose " + kind.toLowerCase(),
            <EntityPicker
              season={d.season}
              key={d.subject}
              compact
              label={kind}
              team={team}
              selected={who}
              options={names && (team ? names.teams : names.players)}
              omit={team ? d.against : d.partner}
              retry={retry}
              onPick={(person) => {
                remember(person);
                change(
                  { selected: person.id },
                  d.record ? "Opponent" : "Stats",
                );
              }}
            />,
          )}
      {row(
        d.record
          ? "Show"
          : stats.every((s) => s.startsWith("avg_"))
            ? "Per game"
            : "Statistics",
        d.record ? "Record" : pickedStats || "Choose stats",
        <>
          <div className="statPicks">
            <div className="guidePicks">
              {team && !rank && (
                <button
                  type="button"
                  aria-pressed={d.record}
                  onClick={() => change({ record: true, measures: [] })}
                >
                  Record
                </button>
              )}
              {starterStats.map(statButton)}
              {stats.filter((k) => !starterStats.includes(k)).map(statButton)}
            </div>
            <details>
              <summary>More stats</summary>
              <div className="guidePicks">
                {otherStats.filter((k) => !stats.includes(k)).map(statButton)}
              </div>
            </details>
          </div>
          {rank && stats.length > 1 && (
            <small>Ranked by {titleFor(stats[0])}.</small>
          )}
        </>,
        "Stats",
      )}
      {!rank &&
        (!team || d.state) &&
        row(
          "Teammate",
          teammate
            ? teammate[0].toUpperCase() + teammate.slice(1)
            : "All games",
          <>
            {!who ? (
              <small>Choose a {kind.toLowerCase()} first.</small>
            ) : (
              <>
                <div className="guidePicks">
                  <button
                    type="button"
                    aria-pressed={!d.state}
                    onClick={() =>
                      change({ state: "", partner: undefined }, "")
                    }
                  >
                    All games
                  </button>
                  {pair.slice(0, 1).flatMap((mate) =>
                    (["without", "with"] as const).map((state) => (
                      <button
                        type="button"
                        key={state}
                        aria-pressed={
                          d.state === state && mate.id === d.partner
                        }
                        onClick={() => {
                          remember(mate);
                          change({ state, partner: mate.id }, "");
                        }}
                      >
                        {state === "with" ? "With" : "Without"}{" "}
                        {surname(mate.name)}
                      </button>
                    )),
                  )}
                </div>
                <EntityPicker
                  season={d.season}
                  label="Choose teammate"
                  selected={partner}
                  options={names && mates}
                  omit={team ? undefined : who.id}
                  retry={retry}
                  onPick={(i) => {
                    remember(i);
                    change({ partner: i.id, state: d.state || "both" });
                  }}
                />
                {partner && (
                  <Segments
                    label={partner.name}
                    choices={
                      [
                        ["without", "Without"],
                        ["with", "With"],
                        ["both", "Both"],
                      ] as const
                    }
                    value={d.state}
                    onPick={(state) => change({ state }, "")}
                  />
                )}
              </>
            )}
          </>,
        )}
      {(team || d.against || d.division) &&
        row(
          "Opponent",
          opponent?.name ?? d.division ?? "All teams",
          <>
            <div className="guidePicks">
              <button
                type="button"
                aria-pressed={!d.against && !d.division}
                onClick={() =>
                  change({ against: undefined, division: undefined }, "")
                }
              >
                All teams
              </button>
            </div>
            <details open={!!d.division}>
              <summary>By division</summary>
              <div className="guidePicks">
                {contexts.division.values.map((v) => (
                  <button
                    type="button"
                    key={v}
                    aria-pressed={v === d.division}
                    onClick={() =>
                      change({ division: v, against: undefined }, "")
                    }
                  >
                    {v}
                  </button>
                ))}
              </div>
            </details>
            <EntityPicker
              season={d.season}
              team
              label="Choose opponent"
              selected={opponent}
              options={names && names.teams}
              omit={team ? who?.id : undefined}
              retry={retry}
              onPick={(i) => {
                remember(i);
                change({ against: i.id, division: undefined }, "");
              }}
            />
          </>,
        )}
      {row(
        "Game result",
        results.find(([id]) => id === d.result)![1] +
          (d.venue
            ? " · " +
              (d.venue === "away"
                ? "Road"
                : d.venue === "home"
                  ? "Home"
                  : "Neutral")
            : ""),
        <>
          <Segments
            label="Game result"
            hideLabel
            value={d.result}
            choices={results}
            onPick={(result) =>
              change({ result }, last && result ? "Count" : "")
            }
          />
          <Segments
            label="Venue"
            value={d.venue}
            choices={
              [
                ["", "All"],
                ["home", "Home"],
                ["away", "Road"],
                ["neutral", "Neutral"],
              ] as const
            }
            onPick={(venue) => change({ venue })}
          />
        </>,
      )}
      {row(
        "Time span",
        last ? "Last " + last : "Full season",
        <div className="guidePicks">
          {[0, 5, 10, 20].map((n) => (
            <button
              type="button"
              key={n}
              aria-pressed={(d.last ?? 0) === n}
              onClick={() =>
                change({ last: n || undefined }, n && d.result ? "Count" : "")
              }
            >
              {n ? "Last " + n : "Full season"}
            </button>
          ))}
        </div>,
      )}
      {last &&
        d.result &&
        row(
          "Count",
          count[Number(d.within)],
          <div className="guidePicks countPicks">
            {count.map((value, i) => (
              <button
                type="button"
                key={i}
                aria-pressed={d.within === !!i}
                onClick={() => change({ within: !!i })}
              >
                {value}
                {d.within === !!i && <Icon name="tick" size={16} />}
              </button>
            ))}
          </div>,
        )}
      {rank &&
        row(
          "Minimum games",
          d.minimum === 1 ? "Any" : String(d.minimum),
          <>
            <div className="guidePicks">
              {[1, 5, 10, 20, 40].map((n) => (
                <button
                  type="button"
                  key={n}
                  aria-pressed={d.minimum === n}
                  onClick={() => change({ minimum: n })}
                >
                  {n === 1 ? "Any" : n}
                </button>
              ))}
            </div>
            <label>
              Games played
              <input
                type="number"
                inputMode="numeric"
                min="1"
                max="10000"
                required
                value={d.minimum || ""}
                onChange={(e) => change({ minimum: Number(e.target.value) })}
              />
            </label>
          </>,
        )}
      {error && <div role="alert">{error}</div>}
      <button
        className="primaryAction"
        type="submit"
        disabled={!q || !!error || busy}
      >
        Search <Icon name="submit" size={16} />
      </button>
      <div className="guideActions">
        <button type="button" onClick={cancel}>
          Cancel
        </button>
        {q && !error && (
          <button
            type="button"
            onClick={(e) => {
              if (e.currentTarget.form?.reportValidity()) asText(q);
            }}
          >
            Edit as text
          </button>
        )}
        {!editing && (
          <button
            type="button"
            onClick={() => {
              onEdit();
              select(undefined);
              save({});
              keep([]);
              open("");
            }}
          >
            Start over
          </button>
        )}
      </div>
      <button
        className="goFurther"
        type="button"
        onClick={(e) => {
          if (e.currentTarget.form?.reportValidity()) advanced(q ?? "game");
        }}
      >
        <Icon name="sliders" size={16} />
        {q ? "Edit all fields" : "Advanced research"}
        <Icon name="forward" size={14} />
      </button>
    </form>
  );
}
