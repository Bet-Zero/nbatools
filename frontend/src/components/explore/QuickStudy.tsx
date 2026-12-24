import { useState } from "react";
import type { StudyRequest, Stage, Test } from "../../api/study";
import { describeStage, shapes, readable, changed } from "../../lib/studies";
import { budgetError, validRequest } from "../../lib/answerLink";

type Props = {
  initial: StudyRequest;
  view: string;
  apply: (q: StudyRequest) => void;
  edit: () => void;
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
  const [error, fail] = useState("");
  const step = stages[at];
  const rank = step.rank;
  function update(next: Stage) {
    set(changed(stages, at, next));
    fail("");
  }
  return (
    <form
      className="subpanel quickBoard"
      onSubmit={(event) => {
        event.preventDefault();
        const next = { ...initial, stages };
        if (!validRequest(next))
          return fail(
            "Check all dates, values and dependent steps. Open Guided to edit the full study.",
          );
        const error = budgetError({ request: next });
        if (error) return fail(error);
        apply(next);
      }}
    >
      <h3>Quick edit</h3>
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
      <p>{describeStage(step, shapes(stages).get(step.name))}</p>
      {"season" in step && (
        <>
          <label>
            First season
            <input
              required
              pattern="[0-9]{4}-[0-9]{2}"
              value={step.season}
              onChange={(e) => update({ ...step, season: e.target.value })}
            />
          </label>
          {step.end_season && (
            <label>
              Last season
              <input
                required
                pattern="[0-9]{4}-[0-9]{2}"
                value={step.end_season}
                onChange={(e) =>
                  update({ ...step, end_season: e.target.value })
                }
              />
            </label>
          )}
          <label>
            Competition
            <select
              value={step.season_type}
              onChange={(e) =>
                update({
                  ...step,
                  season_type: e.target.value as typeof step.season_type,
                })
              }
            >
              <option>Regular Season</option>
              <option>Playoffs</option>
            </select>
          </label>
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
      {error && <p role="alert">{error}</p>}
      <button type="submit">Update answer</button>
      <button type="button" onClick={edit}>
        All fields in Guided
      </button>
      <button type="button" onClick={cancel}>
        Cancel
      </button>
    </form>
  );
}
