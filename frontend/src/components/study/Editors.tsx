import { useState } from "react";
import type { Common, Formula, Ranking, Test } from "../../api/study";
import { comparisons } from "../../lib/statLines";
import {
  options,
  changed,
  type Options,
  operations,
  type Shape,
} from "../../lib/studies";
import { Button } from "../../design-system";
import styles from "./Study.module.css";

export function PickOne<T extends string>({
  label,
  value,
  items,
  change,
  empty,
}: {
  label: string;
  value: T | undefined;
  items: Options;
  change: (v: T) => void;
  empty?: string;
}) {
  const choices = options(items);
  const valid = value !== undefined && Object.hasOwn(choices, value);
  return (
    <label>
      {label}
      <select
        value={valid ? value : ""}
        required={!empty}
        onChange={(e) => change(e.target.value as T)}
      >
        <option value="" disabled={!empty}>
          {empty ?? (value ? "Check " + value : "Choose")}
        </option>
        {Object.entries(choices).map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}
export function Many<T extends string>({
  label,
  items,
  values,
  change,
  max = 6,
  min = 0,
}: {
  label: string;
  items: Options;
  values: T[];
  change: (v: T[]) => void;
  max?: number;
  min?: number;
}) {
  const choices = options(items);
  const available = Object.fromEntries(
    Object.entries(choices).filter(([k]) => !values.includes(k as T)),
  );
  return (
    <div className={styles.stack}>
      <div className={styles.row}>
        <strong>{label}</strong>
        {values.map((v, i) => (
          <Button
            size="sm"
            key={i}
            disabled={values.length <= min}
            aria-label={
              "Remove " +
              (Object.hasOwn(choices, v) ? choices[v] : v) +
              " from " +
              label
            }
            onClick={() => change(values.filter((_, j) => j !== i))}
          >
            {Object.hasOwn(choices, v) ? choices[v] : "Check " + v}
            {values.length > min ? " ×" : ""}
          </Button>
        ))}
      </div>
      {values.length < max && Object.keys(available).length > 0 && (
        <PickOne<T>
          label={"Add to " + label}
          items={available}
          value={undefined}
          empty="Choose another…"
          change={(v) => v && change([...values, v])}
        />
      )}
    </div>
  );
}
export function Numeric({
  label,
  value,
  change,
  min = 1,
  max = 100000,
  optional = false,
  decimal = false,
}: {
  label: string;
  value?: number;
  change: (v: number) => void;
  min?: number;
  max?: number;
  optional?: boolean;
  decimal?: boolean;
}) {
  return (
    <label>
      {label}
      <input
        type="number"
        step={decimal ? "any" : 1}
        min={min}
        max={max}
        required={!optional}
        value={Number.isNaN(value) ? "" : (value ?? "")}
        onChange={(e) =>
          change(e.target.value === "" ? Number.NaN : e.target.valueAsNumber)
        }
      />
    </label>
  );
}
export function Identifier({
  label,
  value,
  change,
}: {
  label: string;
  value: string;
  change: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <input
        value={value}
        required
        pattern="[a-z][a-z0-9_]&#123;0,23&#125;"
        maxLength={24}
        title="Start with a lowercase letter. Use lowercase letters, digits and underscores."
        onChange={(e) => change(e.target.value)}
      />
    </label>
  );
}
export function Check({
  text,
  on,
  change,
}: {
  text: string;
  on?: boolean;
  change: (value: boolean) => void;
}) {
  return (
    <label className={styles.check}>
      <input
        type="checkbox"
        checked={!!on}
        onChange={(e) => change(e.target.checked)}
      />
      {text}
    </label>
  );
}
function Operand({
  label,
  value,
  cols,
  change,
}: {
  label: string;
  value: Test["value"];
  cols: Record<string, string>;
  change: (value: Test["value"]) => void;
}) {
  return (
    <>
      <PickOne
        label={label}
        items={{ ...cols, "#": "Constant" }}
        value={typeof value === "number" ? "#" : value}
        change={(v) => change(v === "#" ? 0 : v)}
      />
      {typeof value === "number" && (
        <Numeric
          label={label + " value"}
          min={-100000}
          decimal
          value={Number.isFinite(value) ? value : undefined}
          change={change}
        />
      )}
    </>
  );
}
function Tests({
  tests,
  cols,
  change,
}: {
  tests: Test[];
  cols: Record<string, string>;
  change: (v: Test[]) => void;
}) {
  return (
    <div className={styles.stack}>
      {tests.map((test, i) => {
        const update = (patch: Partial<Test>) =>
          change(changed(tests, i, { ...test, ...patch }));
        return (
          <div key={i} className={styles.fields}>
            <PickOne
              label="Test column"
              items={cols}
              value={test.column}
              change={(column) => update({ column })}
            />
            <PickOne<Test["op"]>
              label="Comparison"
              items={comparisons}
              value={test.op}
              change={(op) => update({ op })}
            />
            <Operand
              label="Compare with"
              cols={cols}
              value={test.value}
              change={(value) => update({ value })}
            />
            <Button size="sm" onClick={() => change(changed(tests, i))}>
              Remove condition
            </Button>
          </div>
        );
      })}
      <div>
        <Button
          size="sm"
          onClick={() =>
            change([
              ...tests,
              { column: Object.keys(cols)[0], op: "ge", value: 0 },
            ])
          }
        >
          Add condition
        </Button>
      </div>
    </div>
  );
}
export function Calculations({
  stage,
  shape,
  change,
}: {
  stage: Common;
  shape: Shape;
  change: (s: Partial<Common>) => void;
}) {
  const formulas = stage.compute ?? [],
    rank = stage.rank;
  const [kind, setKind] = useState<Formula["op"]>("difference");
  const cols = [...shape.base, ...formulas.map((f) => f.id)];
  const apply = (patch: Partial<Ranking>) =>
    change({ rank: { column: cols[0], order: "desc", ...rank, ...patch } });
  return (
    <>
      <details className={styles.section} open={!!formulas.length}>
        <summary>Calculations · {formulas.length}</summary>
        <div className={styles.stack}>
          {formulas.map((f, i) => {
            const available = [
              ...shape.base,
              ...formulas.slice(0, i).map((x) => x.id),
            ];
            const update = (p: Partial<Formula>) =>
              change({ compute: changed(formulas, i, { ...f, ...p }) });
            return (
              <div key={i} className={styles.box}>
                <div className={styles.fields}>
                  <Identifier
                    label="Column name"
                    value={f.id}
                    change={(id) => update({ id })}
                  />
                  <PickOne<Formula["op"]>
                    label="Operation"
                    value={f.op}
                    items={operations}
                    change={(op) =>
                      update(
                        op === "count_if"
                          ? {
                              op,
                              args: undefined,
                              tests: f.tests ?? [
                                { column: available[0], op: "ge", value: 10 },
                              ],
                            }
                          : {
                              op,
                              tests: undefined,
                              args: f.args ?? [available[0], available[1] ?? 1],
                            },
                      )
                    }
                  />
                  {f.args?.map((a, j) => (
                    <Operand
                      key={j}
                      cols={options(available, shape.labels)}
                      label={
                        j === 0
                          ? "First value"
                          : f.op === "change"
                            ? "Baseline"
                            : "Second value"
                      }
                      value={a}
                      change={(v) => update({ args: changed(f.args!, j, v) })}
                    />
                  ))}
                </div>
                {f.tests && (
                  <Tests
                    tests={f.tests}
                    cols={options(available, shape.labels)}
                    change={(tests) => update({ tests })}
                  />
                )}
                <div>
                  <Button
                    size="sm"
                    onClick={() => change({ compute: changed(formulas, i) })}
                  >
                    Remove calculation
                  </Button>
                </div>
              </div>
            );
          })}
          <div className={styles.fields}>
            <PickOne<Formula["op"]>
              label="New calculation"
              items={operations}
              value={kind}
              change={setKind}
            />
            <Button
              disabled={!cols.length || formulas.length >= 12}
              onClick={() => {
                const id = "value_" + (formulas.length + 1);
                const f: Formula =
                  kind === "count_if"
                    ? {
                        id,
                        op: kind,
                        tests: [{ column: cols[0], op: "ge", value: 10 }],
                      }
                    : { id, op: kind, args: [cols[0], cols[1] ?? 1] };
                change({ compute: [...formulas, f] });
              }}
            >
              Add calculation
            </Button>
          </div>
          <p>
            Difference uses the first value minus the second. For percentages
            the result is in percentage points. Relative change divides that
            difference by the baseline.
          </p>
        </div>
      </details>
      <details className={styles.section} open={!!stage.having?.length}>
        <summary>
          Keep groups that pass every test · {stage.having?.length ?? 0}
        </summary>
        <p>Use fractions for rates and relative changes. For 50% enter 0.5.</p>
        <Tests
          tests={stage.having ?? []}
          cols={options(cols, shape.labels)}
          change={(having) => change({ having })}
        />
      </details>
      <details className={styles.section} open={!!rank}>
        <summary>Ranking and percentiles</summary>
        <div className={styles.stack}>
          <div className={styles.fields}>
            <PickOne
              label="Rank by"
              items={options(cols, shape.labels)}
              value={rank?.column}
              empty="No ranking"
              change={(column) =>
                column ? apply({ column }) : change({ rank: undefined })
              }
            />
            {rank && (
              <>
                <PickOne<Ranking["order"]>
                  label="Order"
                  items={{ desc: "Highest first", asc: "Lowest first" }}
                  value={rank.order}
                  change={(order) => apply({ order })}
                />
                {rank.focus_id !== undefined ? (
                  <Numeric
                    label="Show only this NBA ID after ranking"
                    max={2147483647}
                    optional
                    value={rank.focus_id}
                    change={(v) =>
                      apply({ focus_id: Number.isNaN(v) ? undefined : v })
                    }
                  />
                ) : (
                  <Numeric
                    label="Top ranks, including ties"
                    optional
                    value={rank.top}
                    change={(v) =>
                      apply({ top: Number.isNaN(v) ? undefined : v })
                    }
                  />
                )}
              </>
            )}
          </div>
          {rank && (
            <>
              <Many
                label="Rank separately within"
                values={rank.within ?? []}
                items={shape.keys}
                max={shape.keys.length - 1}
                change={(within) => apply({ within })}
              />
              <Check
                text="Show percentile, splitting tied weight evenly"
                on={rank.percentile}
                change={(percentile) =>
                  apply({
                    percentile,
                    weight: percentile ? rank.weight : undefined,
                  })
                }
              />
              {rank.percentile && (
                <PickOne
                  label="Weight peers by"
                  items={{ equal: "Equal", ...options(cols, shape.labels) }}
                  value={rank.weight ?? "equal"}
                  change={(weight) => apply({ weight })}
                />
              )}
            </>
          )}
        </div>
      </details>
    </>
  );
}
