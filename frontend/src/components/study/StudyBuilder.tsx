import { recordProblem } from "../../lib/records";
import { useState, type FormEvent, type ReactNode } from "react";
import type {
  Aggregate,
  RatingStage,
  MatchStage,
  Stage,
  StudyRequest,
} from "../../api/study";
import { Button } from "../../design-system";
import { budgetError, validRequest } from "../../lib/answerLink";
import {
  describeStage,
  renameStep,
  ratings,
  playerRatings,
  shapes,
  changed,
  options,
  type Shape,
} from "../../lib/studies";
import { identify, useIdentities } from "../builder/inputs";
import IdentityInput from "../builder/IdentityInput";
import { Calculations, Check, Identifier, Many, PickOne } from "./Editors";
import { examples, newStudy, sample } from "./examples";
import GameFields, { Seasons } from "./GameFields";
import form from "../SearchForm.module.css";
import styles from "./Study.module.css";

const kinds = {
  games: "Game sample",
  match: "Compare or attach",
  summary: "Summarize",
  derive: "Calculate on a result",
  ratings: "Season ratings",
};
const aggregates = {
  count: "Count rows",
  distinct: "Count distinct keys",
  sum: "Sum",
  mean: "Mean",
  median: "Exact median",
  sd: "Population SD",
  min: "Minimum",
  max: "Maximum",
};

function RatingFields({
  stage,
  change,
}: {
  stage: RatingStage;
  change: (stage: RatingStage) => void;
}) {
  const [text, setText] = useState<string>();
  const players = !!stage.player_ids;
  const { names } = useIdentities(stage, players);
  return (
    <>
      <Seasons
        source={stage}
        change={(patch) => change({ ...stage, ...patch })}
      />
      <div className={styles.fields}>
        <PickOne
          label="Season ratings for"
          items={{ team: "Teams", player: "Selected players" }}
          value={players ? "player" : "team"}
          change={(scope) => {
            setText(undefined);
            change({
              ...stage,
              player_ids: scope === "player" ? [] : undefined,
              measures:
                scope === "player"
                  ? stage.measures.filter((m) => m !== "pace")
                  : stage.measures,
            });
          }}
        />
        {players && (
          <IdentityInput
            label="Players"
            names={names?.players}
            text={text ?? stage.player_ids?.join(", ") ?? ""}
            setText={(value) => {
              setText(value);
              change({
                ...stage,
                player_ids: identify(value, names?.players) ?? [],
              });
            }}
          />
        )}
      </div>
      <Many
        label="Season measures"
        items={players ? Object.fromEntries(playerRatings) : ratings}
        values={stage.measures}
        min={1}
        change={(measures) => change({ ...stage, measures })}
      />
    </>
  );
}

function StageSource({
  stage,
  shape,
  earlier,
  change,
}: {
  stage: Stage;
  shape: Shape;
  earlier: Map<string, Shape>;
  change: (s: Stage) => void;
}) {
  const names = [...earlier.keys()];
  if (stage.kind === "games")
    return (
      <GameFields
        s={stage}
        shape={shape}
        earlier={earlier}
        change={(p) => change({ ...stage, ...p })}
      />
    );
  if (stage.kind === "ratings")
    return <RatingFields stage={stage} change={change} />;
  if (stage.kind === "match")
    return (
      <>
        <div className={styles.fields}>
          <PickOne
            label="First sample"
            items={names}
            value={stage.left}
            change={(left) => change({ ...stage, left })}
          />
          <PickOne
            label="Second sample"
            items={names}
            value={stage.right}
            change={(right) =>
              change({ ...stage, right, on: earlier.get(right)?.keys ?? [] })
            }
          />
          <PickOne<NonNullable<MatchStage["mode"]>>
            label="Match"
            items={{ pair: "One to one", benchmark: "Many to one" }}
            value={stage.mode ?? "pair"}
            change={(mode) => change({ ...stage, mode })}
          />
        </div>
        <Many
          label="Match by"
          items={
            earlier
              .get(stage.left)
              ?.keys.filter((k) =>
                earlier.get(stage.right)?.keys.includes(k),
              ) ?? []
          }
          values={stage.on}
          change={(on) => change({ ...stage, on })}
        />
        <p>
          Match every key of the second sample. A league benchmark can use no
          keys. Only qualified groups on both sides enter the comparison.
        </p>
      </>
    );
  const input = earlier.get(stage.source);
  return (
    <>
      <PickOne
        label="Source stage"
        items={names}
        value={stage.source}
        change={(source) => change({ ...stage, source })}
      />
      {stage.kind === "summary" && (
        <>
          <Many
            label="Summarize by"
            values={stage.by}
            items={input?.keys ?? []}
            change={(by) =>
              change({
                ...stage,
                by,
                count_empty: by.length ? undefined : stage.count_empty,
              })
            }
          />
          {!stage.by.length &&
            stage.metrics.every(
              (m) => m.op === "count" || m.op === "distinct",
            ) && (
              <Check
                text="Count a verified empty sample as zero"
                on={stage.count_empty}
                change={(count_empty) => change({ ...stage, count_empty })}
              />
            )}
          {stage.metrics.map((m, i) => {
            const patch = (p: Partial<Aggregate>) =>
              change({
                ...stage,
                count_empty:
                  p.op && p.op !== "count" && p.op !== "distinct"
                    ? undefined
                    : stage.count_empty,
                metrics: changed(stage.metrics, i, { ...m, ...p }),
              });
            return (
              <div key={i} className={styles.fields}>
                <Identifier
                  label="Summary column"
                  value={m.id}
                  change={(id) => patch({ id })}
                />
                <PickOne<Aggregate["op"]>
                  label="Summary"
                  value={m.op}
                  items={aggregates}
                  change={(op) =>
                    patch({
                      op,
                      column:
                        op === "count"
                          ? undefined
                          : op === "distinct"
                            ? input?.keys[0]
                            : input?.columns[0],
                      weight: op === "mean" ? "equal" : undefined,
                    })
                  }
                />
                {m.op !== "count" && (
                  <PickOne
                    label="Summarize"
                    value={m.column}
                    items={
                      m.op === "distinct"
                        ? (input?.keys ?? [])
                        : options(input?.columns ?? [], input?.labels)
                    }
                    change={(column) => patch({ column })}
                  />
                )}
                {m.op === "mean" && (
                  <PickOne
                    label="Weight by"
                    value={m.weight ?? "equal"}
                    items={{
                      equal: "Equal",
                      ...options(input?.columns ?? [], input?.labels),
                    }}
                    change={(weight) => patch({ weight })}
                  />
                )}
                <Button
                  size="sm"
                  disabled={stage.metrics.length === 1}
                  onClick={() =>
                    change({ ...stage, metrics: changed(stage.metrics, i) })
                  }
                >
                  Remove summary
                </Button>
              </div>
            );
          })}
          <div>
            <Button
              size="sm"
              disabled={stage.metrics.length >= 12}
              onClick={() =>
                change({
                  ...stage,
                  metrics: [
                    ...stage.metrics,
                    { id: "count_" + (stage.metrics.length + 1), op: "count" },
                  ],
                })
              }
            >
              Add summary column
            </Button>
          </div>
        </>
      )}
    </>
  );
}

function addStage(kind: Stage["kind"], stages: Stage[]): Stage {
  let n = stages.length + 1;
  while (stages.some((s) => s.name === "step_" + n)) n++;
  const name = "step_" + n;
  const source = stages.at(-1)!.name;
  if (kind === "games") return sample(name);
  if (kind === "ratings")
    return {
      name,
      kind,
      season: "2023-24",
      season_type: "Regular Season",
      measures: ["def_rating"],
    };
  if (kind === "derive") return { kind, source, name };
  if (kind === "summary")
    return {
      name,
      kind,
      source,
      by: [],
      metrics: [{ id: "rows", op: "count" }],
    };
  const map = shapes(stages);
  const left = stages.at(-2)!.name;
  const on = map.get(source)!.keys;
  return {
    name,
    kind,
    left,
    right: source,
    on,
    mode: on.length === map.get(left)!.keys.length ? "pair" : "benchmark",
  };
}

function problem(stages: Stage[]) {
  const seen = new Set<string>();
  for (const s of stages) {
    if (seen.has(s.name)) return "Name each stage once.";
    if (
      ("source" in s && !seen.has(s.source)) ||
      (s.kind === "match" && (!seen.has(s.left) || !seen.has(s.right)))
    )
      return "Use earlier stages as sources.";
    if (
      s.kind === "ratings" &&
      s.player_ids &&
      (!s.player_ids.length || s.player_ids.includes(0))
    )
      return "Choose a player for these ratings.";
    if (s.kind === "ratings" && !s.measures.length)
      return "Choose a season rating.";
    if (s.kind === "games") {
      if (
        [s.player_ids, s.team_ids, s.opponent_ids, s.shots?.assisted_by].some(
          (ids) => ids?.includes(0),
        )
      )
        return "Choose a matching name or use the numeric NBA ID.";
      const sourceProblem = recordProblem(s);
      if (sourceProblem) return sourceProblem;
      if (s.opposed && s.player_ids?.length !== 2)
        return "Choose two players for head-to-head games.";
      if (s.grid && s.rank) return "Clear ranking to include empty grid cells.";
      if (s.bands?.some((b) => b.cuts.some((v, i) => i && b.cuts[i - 1] >= v)))
        return "Enter increasing range breaks.";
      if (s.window?.reset === "season" && !s.by?.includes("season"))
        return "Add season to the group keys for yearly windows.";
      if (s.by?.length && !s.by.includes(s.subject ?? "player"))
        return "Include the subject in the group keys.";
    }
    seen.add(s.name);
  }
  return "";
}

// Closed samples can reference many different seasons. Wait until the
// step is visited to mount its editor, then retain incomplete text on close.
function StepPanel({
  open,
  heading,
  children,
}: {
  open: boolean;
  heading: ReactNode;
  children: ReactNode;
}) {
  const [visited, visit] = useState(open);
  return (
    <details
      className={styles.stage}
      open={open}
      onToggle={(event) => {
        if (event.currentTarget.open) visit(true);
      }}
    >
      <summary>{heading}</summary>
      {(visited || open) && children}
    </details>
  );
}

interface Props {
  initial: StudyRequest;
  busy: boolean;
  onEdit: () => void;
  onText?:(q:StudyRequest)=>void;
  onSearch: (q: StudyRequest) => void;
}
export default function StudyBuilder({
  initial,
  busy,
  onEdit,
  onSearch,onText,
}: Props) {
  const [stages, setStages] = useState(initial.stages);
  const [example, setExample] = useState("");
  const [generation, setGeneration] = useState(0);
  const [issue, setIssue] = useState("");
  const [next, setNext] = useState<Stage["kind"]>("games");
  const map = shapes(stages);
  function update(list: Stage[], reset = false) {
    onEdit();
    setStages(list);
    setIssue("");
    if (reset) setGeneration((n) => n + 1);
  }
  function run(e: FormEvent) {
    e.preventDefault();
    const request: StudyRequest = {
      version: "2",
      stages: JSON.parse(JSON.stringify(stages)),
    };
    const error = problem(stages) || budgetError({ request });
    if (error || !validRequest(request)) {
      setIssue(
        error ||
          "Check names, columns, game filters, ranges and qualification rules.",
      );
      return;
    }
    if(onText&&((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)?.value==="text")onText(request)
    else onSearch(request);
  }
  return (
    <form aria-label="Analysis builder" className={form.form} onSubmit={run}>
      <div className={styles.header}>
        <h2>Compare &amp; calculate</h2>
        <p>Each step can use the full results of earlier steps, across all pages.</p>
        <div className={styles.fields}>
          <PickOne
            label="Starting example"
            items={Object.keys(examples)}
            value={example}
            empty="Choose an example"
            change={setExample}
          />
          <Button
            disabled={!example}
            onClick={() => update(newStudy(example).stages, true)}
          >
            Load example
          </Button>
        </div>
      </div>
      {stages.map((stage, i) => {
        const change = (v: Stage) => update(changed(stages, i, v));
        const earlier = shapes(stages.slice(0, i));
        const shape = map.get(stage.name)!;
        return (
          <StepPanel
            key={generation + "-" + i}
            open={i === stages.length - 1}
            heading={
              <>
                <span className={styles.step}>{i + 1}</span> {kinds[stage.kind]}{" "}
                <span className={styles.stepName}>
                  {stage.name.replaceAll("_", " ")}
                </span>
                <small>{describeStage(stage, shape)}</small>
              </>
            }
          >
            <div className={styles.stack}>
              <div className={styles.fields}>
                <Identifier
                  label="Step name"
                  value={stage.name}
                  change={(name) => update(renameStep(stages, i, name))}
                />
                <Button
                  disabled={stages.length === 1}
                  size="sm"
                  onClick={() => update(changed(stages, i), true)}
                >
                  Remove step
                </Button>
                {stage.kind === "games" && (
                  <Button
                    size="sm"
                    onClick={() =>
                      update([
                        ...stages,
                        {
                          ...structuredClone(stage),
                          name: addStage("games", stages).name,
                        },
                      ])
                    }
                  >
                    Copy sample
                  </Button>
                )}
              </div>
              <StageSource
                stage={stage}
                shape={shape}
                earlier={earlier}
                change={change}
              />
              <Calculations
                stage={stage}
                shape={shape}
                change={(p) => change({ ...stage, ...p })}
              />
            </div>
          </StepPanel>
        );
      })}
      <div className={styles.fields}>
        <PickOne<Stage["kind"]>
          label="Next step"
          items={kinds}
          value={next}
          change={setNext}
        />
        <Button
          onClick={() => update([...stages, addStage(next, stages)])}
          disabled={
            stages.length >= 12 || (next === "match" && stages.length < 2)
          }
        >
          Add step
        </Button>
      </div>
      {issue && <p role="alert">{issue}</p>}
      <Button type="submit" variant="primary" disabled={busy}>
        {busy ? "Calculating…" : "Run analysis"}
      </Button>
      {onText&&<Button type="submit" value="text" disabled={busy}>Edit as text</Button>}
    </form>
  );
}
