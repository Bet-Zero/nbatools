import { useState } from "react";
import type { StudyRequest, Stage, Test } from "../../api/study";
import { describeStage, shapes, readable, changed } from "../../lib/studies";
import QuickForm from "./QuickForm";
import { SeasonChoice, Segments } from "./Controls";
import { competitions } from "./choices";

type Props = {
  initial: StudyRequest;
  view: string;
  apply: (q: StudyRequest) => void;
  edit: (draft: StudyRequest) => void;
  cancel: () => void;
};

function NumericTest({
  test,
  replace,
}: {
  test: Test;
  replace: (t: Test) => void;
}) {
  if (typeof test.value !== "number") return null;
  return (
    <label>
      {readable(test.column)}{" "}
      {{ ge: "≥", gt: ">", lt: "<", le: "≤", eq: "=", ne: "≠" }[test.op]}
      <input
        type="number"
        step="any"
        required
        value={test.value}
        onChange={(e) => replace({ ...test, value: Number(e.target.value) })}
      />
    </label>
  );
}

export default function QuickStudy({
  initial,
  view,
  apply,
  edit,
  cancel,
}: Props) {
  const [stages, set] = useState(initial.stages);
  const [at, select] = useState(
    initial.stages.findIndex((s) => s.name === view),
  );
  const step = stages[at];
  const rank = step.rank;
  function update(next: Stage) {
    set(changed(stages, at, next));
  }
  return (
    <QuickForm
      cancel={cancel}
      request={{ ...initial, stages }}
      apply={apply}
      edit={edit}
    >
      <div className="questionPreview" aria-live="polite">
        <b>
          Step {at + 1} of {stages.length}
        </b>
        {describeStage(step, shapes(stages).get(step.name))}
      </div>
      <label>
        Step
        <select
          aria-label="Step"
          value={at}
          onChange={(e) => select(Number(e.target.value))}
        >
          {stages.map((s, i) => (
            <option key={s.name} value={i}>
              {i + 1} · {readable(s.name)}
            </option>
          ))}
        </select>
      </label>
      {"season" in step && (
        <>
          <SeasonChoice
            initial={step.season}
            label={step.end_season ? "First season" : "Season"}
            value={step.season}
            onPick={(season) => update({ ...step, season })}
          />
          {step.end_season && (
            <SeasonChoice
              initial={step.end_season}
              label="Last season"
              value={step.end_season}
              onPick={(end_season) => update({ ...step, end_season })}
            />
          )}
          <Segments
            label="Competition"
            choices={competitions}
            value={step.season_type}
            onPick={(season_type) => update({ ...step, season_type })}
          />
        </>
      )}
      {step.kind === "games" && step.window?.size != null && (
        <label>
          Window size
          <input
            type="number"
            min={1}
            required
            value={step.window.size}
            onChange={(e) =>
              update({
                ...step,
                window: { ...step.window!, size: Number(e.target.value) },
              })
            }
          />
        </label>
      )}
      {step.kind === "games" &&
        step.minimums?.map((m, i) => (
          <label key={i}>
            Minimum {readable(m.stat)} per {m.by.map(readable).join(" and ")}
            <input
              type="number"
              min={1}
              required
              value={m.minimum}
              onChange={(e) =>
                update({
                  ...step,
                  minimums: changed(step.minimums!, i, {
                    ...m,
                    minimum: Number(e.target.value),
                  }),
                })
              }
            />
          </label>
        ))}
      {step.kind === "games" &&
        step.compute?.map((formula, i) =>
          formula.tests?.map(
            (test, j) =>
              step.measures.includes(test.column) && (
                <NumericTest
                  key={formula.id + "-" + j}
                  test={test}
                  replace={(next) =>
                    update({
                      ...step,
                      compute: changed(step.compute!, i, {
                        ...formula,
                        tests: changed(formula.tests!, j, next),
                      }),
                    })
                  }
                />
              ),
          ),
        )}
      {step.having?.map((h, i) => (
        <NumericTest
          key={i}
          test={h}
          replace={(next) =>
            update({ ...step, having: changed(step.having!, i, next) })
          }
        />
      ))}
      {rank && (
        <>
          <label>
            Rank cutoff including ties
            <input
              type="number"
              min={1}
              placeholder="All"
              value={rank.top ?? ""}
              onChange={(e) =>
                update({
                  ...step,
                  rank: {
                    ...rank,
                    top: e.target.value ? Number(e.target.value) : undefined,
                  },
                })
              }
            />
          </label>
          <label>
            Rank order
            <select
              value={rank.order}
              onChange={(e) =>
                update({
                  ...step,
                  rank: { ...rank, order: e.target.value as "asc" | "desc" },
                })
              }
            >
              <option value="asc">Lowest first</option>
              <option value="desc">Highest first</option>
            </select>
          </label>
        </>
      )}
    </QuickForm>
  );
}
