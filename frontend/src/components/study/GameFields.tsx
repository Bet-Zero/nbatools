import { useState } from "react";
import { metricLabels, type Step, type Identities } from "../../api/search";
import type {
  Binding,
  Boundary,
  Clock,
  GameStage,
  Source,
  StudyFloor,
  StudyDimension,
} from "../../api/study";
import { currentSeasonYear, seasonName } from "../../lib/search";
import {
  allowsMetric,
  changeGroups,
  isAction,
  isCollection,
  scopedDimensions,
  scopedFloors,
  scopedMeasures,
} from "../../lib/records";
import RecordFields from "./RecordFields";
import { modes, clocks, changed, type Shape } from "../../lib/studies";
import { Button } from "../../design-system";
import IdentityInput from "../builder/IdentityInput";
import Filters from "../builder/Filters";
import {
  identify,
  resolveStep,
  useIdentities,
  type Draft,
} from "../builder/inputs";
import { Check, Identifier, Many, Numeric, PickOne } from "./Editors";
import { floor } from "./examples";
import styles from "./Study.module.css";

export function Seasons({
  source,
  change,
}: {
  source: Source;
  change: (v: Partial<Source>) => void;
}) {
  const current = currentSeasonYear();
  const seasons = Array.from({ length: current - 1995 }, (_, i) =>
    seasonName(current - i),
  );
  return (
    <div className={styles.fields}>
      <PickOne
        label="Season"
        items={seasons}
        value={source.season}
        change={(season) => change({ season })}
      />
      <PickOne
        label="Through season"
        items={seasons.filter((y) => y >= source.season)}
        value={source.end_season ?? undefined}
        empty="One season"
        change={(v) => change({ end_season: v || undefined })}
      />
      <PickOne<Source["season_type"]>
        label="Competition"
        items={["Regular Season", "Playoffs"]}
        value={source.season_type}
        change={(season_type) => change({ season_type })}
      />
    </div>
  );
}

function Steps({
  steps,
  change,
  names,
  subject,
  sample,
  after = false,
}: {
  steps?: Step[];
  change: (v: Step[]) => void;
  names?: Identities | null;
  subject: GameStage["subject"];
  sample: GameStage;
  after?: boolean;
}) {
  const [draft, setDraft] = useState<Draft[]>(steps ?? []);
  return (
    <Filters
      depth={after ? 2 : 1}
      sample={sample}
      period={sample.period}
      steps={draft}
      subject={subject}
      names={names}
      onChange={(list) => {
        setDraft(list);
        change(list.map((s) => resolveStep(s, names)));
      }}
    />
  );
}

function WindowFields({
  value: w,
  change,
  names,
  subject,
  sample,
}: {
  value?: Clock;
  change: (value?: Clock) => void;
  names?: Identities | null;
  subject: GameStage["subject"];
  sample: GameStage;
}) {
  const patch = (p: Partial<Clock>) => change({ mode: "last", ...w, ...p });
  return (
    <details open={!!w} className={styles.section}>
      <summary>Time windows and age</summary>
      <div className={styles.stack}>
        <div className={styles.fields}>
          <PickOne<Clock["mode"]>
            label="Window"
            value={w?.mode}
            items={modes}
            empty="Full sample"
            change={(mode) =>
              mode
                ? patch({
                    mode,
                    size: mode === "running" ? undefined : (w?.size ?? 10),
                  })
                : change()
            }
          />
          {w && (
            <>
              {w.mode !== "running" && (
                <Numeric
                  label="Window size"
                  max={5000}
                  value={w.size}
                  change={(size) => patch({ size })}
                />
              )}
              <PickOne<NonNullable<Clock["clock"]>>
                label="Clock"
                value={w.clock ?? "appearance"}
                items={clocks}
                change={(clock) => patch({ clock })}
              />
              <PickOne<NonNullable<Clock["reset"]>>
                label="Count from"
                value={w.reset ?? "sample"}
                items={{
                  sample: "Start of sample",
                  season: "Each season",
                  career: "Verified career start",
                }}
                change={(reset) => patch({ reset })}
              />
              <Numeric
                label="Break after days"
                optional
                value={w.max_gap}
                max={365}
                change={(v) => patch({ max_gap: v || undefined })}
              />
            </>
          )}
        </div>
        {w && (
          <>
            <p>
              Apply after counting the window. A player keeps their original
              appearance number.
            </p>
            {subject !== "team" && (
              <div className={styles.fields}>
                <Numeric
                  label="Minimum age"
                  max={100}
                  optional
                  value={w.min_age}
                  change={(v) => patch({ min_age: v || undefined })}
                />
                <Numeric
                  label="Maximum age"
                  max={100}
                  optional
                  value={w.max_age}
                  change={(v) => patch({ max_age: v || undefined })}
                />
              </div>
            )}
            <Steps
              sample={sample}
              after
              names={names}
              subject={subject}
              steps={w.after}
              change={(after) => patch({ after })}
            />
          </>
        )}
      </div>
    </details>
  );
}
function Reference({
  earlier,
  value,
  change,
  boundary = false,
}: {
  earlier: Map<string, Shape>;
  value?: Binding | Boundary;
  change: (v?: Binding | Boundary) => void;
  boundary?: boolean;
}) {
  const previous = value && earlier.get(value.stage);
  return (
    <div className={styles.fields}>
      <PickOne
        label={boundary ? "Date boundary from" : "Require membership in"}
        value={value?.stage}
        items={[...earlier.keys()]}
        empty="No reference"
        change={(stage) => {
          if (!stage) {
            change();
            return;
          }
          const ref = {
            stage,
            on: Object.fromEntries(
              (earlier.get(stage)?.keys ?? []).map((k) => [k, k]),
            ),
          };
          change(boundary ? { ...ref, column: "last_date", op: "gt" } : ref);
        }}
      />
      {value &&
        previous &&
        previous.keys.map((key) => {
          const current = Object.keys(value.on).find(
            (k) => value.on[k] === key,
          );
          return (
            <PickOne
              key={key}
              label={"Match " + key + " to"}
              items={
                ["opponent", "team"].includes(key)
                  ? ["team", "opponent"]
                  : ["player", "passer"].includes(key)
                    ? ["player", "passer"]
                    : [key]
              }
              value={current}
              change={(k) => {
                const on = { ...value.on };
                if (current) delete on[current];
                on[k] = key;
                change({ ...value, on });
              }}
            />
          );
        })}
      {value && "op" in value && (
        <>
          <PickOne<Boundary["op"]>
            label="Game date"
            value={value.op}
            items={{
              gt: "After",
              ge: "On or after",
              lt: "Before",
              le: "On or before",
            }}
            change={(op) => change({ ...value, op })}
          />
          <PickOne
            label="Reference date"
            value={value.column}
            items={previous?.columns ?? []}
            change={(column) => change({ ...value, column })}
          />
        </>
      )}
    </div>
  );
}

const bandStats = Object.fromEntries(
  Object.entries({
    ...metricLabels,
    team_pts: "Team points",
    game_pts: "Full-game points",
    final_team_pts: "Final team points",
    final_opp_pts: "Final opponent points",
    age: "Age",
    gap: "Days between games",
  }).filter(([k]) =>
    [
      "pts",
      "ast",
      "reb",
      "oreb",
      "dreb",
      "blk",
      "stl",
      "tov",
      "pf",
      "minutes",
      "plus_minus",
      "fgm",
      "fga",
      "fg3m",
      "fg3a",
      "ftm",
      "fta",
      "fg_pct",
      "ft_pct",
      "fg3_pct",
      "ts_pct",
      "efg_pct",
      "fta_rate",
      "margin",
      "final_margin",
      "final_abs_margin",
      "game_pts",
      "final_team_pts",
      "final_opp_pts",
      "overtimes",
      "rest",
      "rest_advantage",
      "age",
      "gap",
      "team_pts",
      "opp_pts",
    ].includes(k),
  ),
);

export default function GameFields({
  s,
  shape,
  earlier,
  change,
}: {
  s: GameStage;
  shape: Shape;
  earlier: Map<string, Shape>;
  change: (p: Partial<GameStage>) => void;
}) {
  const hasConditions = !!(
    isAction(s) ||
    s.player_ids ||
    s.team_ids ||
    s.opponent_ids ||
    s.game_ids ||
    s.steps?.length
  );
  const [looking, setLooking] = useState(false);
  const { names, retry } = useIdentities(
    s,
    looking || hasConditions || !!s.window,
  );
  const [texts, setTexts] = useState<Record<string, string>>({});
  const subject = s.subject ?? "player";
  const by = s.by?.length ? s.by : [subject];
  const floors = s.minimums ?? [];
  const bands = s.bands ?? [];
  const keys = scopedDimensions(s);
  const availableBands = Object.fromEntries(
    Object.entries(bandStats)
      .filter(([stat]) => allowsMetric(s, stat))
      .map(([key, label]) => [
        key,
        s.period && key === "margin" ? "Period margin" : label,
      ]),
  );
  const subjectKeys = (key: "team" | "player"): StudyDimension[] =>
    isCollection(s.period) ? [key, "period"] : [key];
  return (
    <>
      <Seasons source={s} change={change} />
      <RecordFields s={s} names={names} change={change} />
      <div className={styles.fields}>
        <PickOne<"player" | "team">
          label="Subject"
          value={subject}
          items={{ player: "Players", team: "Teams" }}
          change={(v) =>
            change({
              subject: v,
              by: subjectKeys(v),
              minimums: floors.map((item) => ({ ...item, by: subjectKeys(v) })),
              player_ids: undefined,
              opposed: undefined,
            })
          }
        />
        <label>
          Start date
          <input
            type="date"
            value={s.start_date ?? ""}
            onChange={(e) =>
              change({ start_date: e.target.value || undefined })
            }
          />
        </label>
        <label>
          End date
          <input
            type="date"
            value={s.end_date ?? ""}
            onChange={(e) => change({ end_date: e.target.value || undefined })}
          />
        </label>
      </div>
      <details
        open={hasConditions}
        onToggle={(event) => setLooking(event.currentTarget.open)}
        className={styles.section}
      >
        <summary>Players, teams and game filters</summary>
        <div className={styles.stack}>
          {names === null && (
            <div>
              Names unavailable. Use NBA IDs.{" "}
              <Button size="sm" onClick={retry}>
                Retry names
              </Button>
            </div>
          )}
          <div className={styles.fields}>
            {(["player_ids", "team_ids", "opponent_ids"] as const).map((k) =>
              k === "player_ids" && subject === "team" ? null : (
                <IdentityInput
                  key={k}
                  label={
                    {
                      player_ids: "Players",
                      team_ids: "Teams",
                      opponent_ids: "Opponents",
                    }[k]
                  }
                  names={k === "player_ids" ? names?.players : names?.teams}
                  text={texts[k] ?? s[k]?.join(", ") ?? ""}
                  setText={(text) => {
                    setTexts({ ...texts, [k]: text });
                    change({
                      [k]:
                        identify(
                          text,
                          k === "player_ids" ? names?.players : names?.teams,
                        ) ?? undefined,
                    });
                  }}
                />
              ),
            )}
            <label>
              Game IDs
              <input
                value={texts.games ?? s.game_ids?.join(", ") ?? ""}
                onChange={(e) => {
                  setTexts({ ...texts, games: e.target.value });
                  change({
                    game_ids: e.target.value
                      ? e.target.value.split(",").map((k) => k.trim())
                      : undefined,
                  });
                }}
              />
            </label>
          </div>
          {subject === "player" &&
            (s.opposed || (!isCollection(s.period) && !isAction(s))) && (
              <Check
                text="Head to head · two players on opposing sides"
                on={s.opposed}
                change={(opposed) => change({ opposed })}
              />
            )}
          <Steps
            sample={s}
            steps={s.steps}
            names={names}
            subject={subject}
            change={(steps) => change({ steps })}
          />
        </div>
      </details>
      {!!earlier.size && (
        <details open={!!s.member || !!s.boundary} className={styles.section}>
          <summary>Match games to an earlier result</summary>
          <div className={styles.stack}>
            <Reference
              earlier={earlier}
              value={s.member}
              change={(member) => change({ member })}
            />
            <Reference
              earlier={earlier}
              boundary
              value={s.boundary}
              change={(boundary) =>
                change({ boundary: boundary as Boundary | undefined })
              }
            />
          </div>
        </details>
      )}
      <WindowFields
        sample={s}
        value={s.window}
        change={(window) => change({ window })}
        names={names}
        subject={subject}
      />
      <div className={styles.fields}>
        <Many
          label="Group by"
          items={keys}
          values={by}
          max={4}
          min={1}
          change={(by) => change(changeGroups(s, by))}
        />
        <Many
          label="Measures"
          items={scopedMeasures(s)}
          values={s.measures}
          max={20}
          min={1}
          change={(measures) => change({ measures })}
        />
      </div>
      <details className={styles.section} open={!!floors.length}>
        <summary>
          Qualification · {floors.length || "1 game by default"}
        </summary>
        <div className={styles.stack}>
          {floors.map((m, i) => {
            const patch = (p: Partial<StudyFloor>) =>
              change({ minimums: changed(floors, i, { ...m, ...p }) });
            return (
              <div key={i} className={styles.box}>
                <div className={styles.fields}>
                  <Numeric
                    label="Minimum"
                    value={m.minimum}
                    change={(minimum) => patch({ minimum })}
                  />
                  <PickOne<StudyFloor["stat"]>
                    label="Minimum unit"
                    items={scopedFloors(s)}
                    value={m.stat}
                    change={(stat) => patch({ stat })}
                  />
                  <Button
                    size="sm"
                    onClick={() => change({ minimums: changed(floors, i) })}
                  >
                    Remove minimum
                  </Button>
                </div>
                <Many
                  label="Qualify by"
                  items={keys}
                  values={m.by}
                  max={4}
                  min={1}
                  change={(by) => patch({ by })}
                />
              </div>
            );
          })}
          <div>
            <Button
              disabled={floors.length >= 8}
              size="sm"
              onClick={() => change({ minimums: [...floors, floor(10, by)] })}
            >
              Add minimum
            </Button>
          </div>
        </div>
      </details>
      <details
        className={styles.section}
        open={!!bands.length || !!s.grid || !!s.subtotals?.length}
      >
        <summary>Ranges, grid and subtotals</summary>
        <div className={styles.stack}>
          {bands.map((b, i) => {
            const patch = (p: Partial<typeof b>) =>
              change({ bands: changed(bands, i, { ...b, ...p }) });
            return (
              <div key={i} className={styles.fields}>
                <Identifier
                  label="Range name"
                  value={b.id}
                  change={(id) => patch({ id })}
                />
                <PickOne
                  label="Group values of"
                  value={b.stat}
                  items={availableBands}
                  change={(stat) => patch({ stat })}
                />
                <label>
                  Breaks, separated by commas
                  <input
                    required
                    value={texts["band" + i] ?? b.cuts.join(", ")}
                    onChange={(e) => {
                      setTexts({ ...texts, ["band" + i]: e.target.value });
                      patch({
                        cuts: e.target.value
                          .split(",")
                          .map((x) => (x.trim() ? Number(x) : NaN)),
                      });
                    }}
                  />
                </label>
                <Button
                  size="sm"
                  onClick={() => change({ bands: changed(bands, i) })}
                >
                  Remove ranges
                </Button>
              </div>
            );
          })}
          <div>
            <Button
              size="sm"
              disabled={bands.length >= 2}
              onClick={() =>
                change({
                  bands: [
                    ...bands,
                    {
                      id: "range_" + (bands.length + 1),
                      stat: "pts",
                      cuts: [10, 20, 30],
                    },
                  ],
                })
              }
            >
              Add ranges
            </Button>
          </div>
          <Check
            text="Show empty cells in a grid"
            on={s.grid}
            change={(grid) => change({ grid })}
          />
          <Many
            label="Subtotal across"
            values={s.subtotals ?? []}
            items={shape.keys.filter(
              (k) => k !== subject && k !== "period" && k !== "passer",
            )}
            change={(subtotals) => change({ subtotals })}
          />
        </div>
      </details>
    </>
  );
}
