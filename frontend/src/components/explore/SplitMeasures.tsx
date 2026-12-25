import type { ColumnId, GameRequest, ResultRow } from "../../api/search";
import catalog from "../../api/statLines.json";
import type { Column } from "./boardColumns";
import { display, splitKeys, titleFor, withMeasures } from "./split";
import { attemptField, primary } from "../../lib/statLines";
import { canUseLine, supported } from "./measureChanges";
import { gameLabel } from "./logs";

export function MeasurePicker({
  q,
  change,
}: {
  q: GameRequest;
  change: (next: GameRequest) => void;
}) {
  const options = splitKeys.filter(
    (k) =>
      supported(q, primary(k).metric, primary(k).calculation) &&
      (k !== "win_pct" ||
        q.subject === "team" ||
        q.analysis?.measures.includes(k) ||
        q.metric === "win_pct"),
  );
  const keys =
    q.analysis?.measures ??
    options.filter(
      (k) =>
        catalog[k].metric === q.metric &&
        catalog[k].calculation === q.calculation,
    );
  const remaining = options.filter((k) => !keys.includes(k));
  const pinned = (key: ColumnId) =>
    q.analysis?.having.some((h) => h.column === key);
  const option = (k: ColumnId) => (
    <option value={k} key={k}>
      {catalog[k].label}
    </option>
  );
  const record = q.calculation === "record";
  return (
    <>
      {q.analysis ? (
        keys.map((key, i) => (
          <div className="spread" key={i}>
            <label>
              Measure {i + 1}
              <select
                aria-label={"Measure " + (i + 1)}
                value={key}
                disabled={pinned(key)}
                onChange={(e) =>
                  change(
                    withMeasures(
                      q,
                      keys.map((k, j) =>
                        i === j ? (e.target.value as ColumnId) : k,
                      ),
                    ),
                  )
                }
              >
                {[key, ...remaining].map(option)}
              </select>
            </label>
            {keys.length > 1 && !pinned(key) && q.analysis?.rank_by !== key && (
              <button
                type="button"
                aria-label={"Remove " + titleFor(key)}
                onClick={() =>
                  change(
                    withMeasures(
                      q,
                      keys.filter((k) => k !== key),
                    ),
                  )
                }
              >
                Remove
              </button>
            )}
          </div>
        ))
      ) : (
        <label>
          Measure
          <select
            aria-label="Measure"
            value={
              record ? "record" : q.calculation === "total" ? keys[0] : q.metric
            }
            onChange={(e) => {
              const key = e.target.value;
              if (key === "record")
                return change({ ...q, metric: "pts", calculation: "record" });
              const selected =
                options.find(
                  (k) =>
                    catalog[k].calculation !== "total" &&
                    catalog[k].metric === key,
                ) ?? (key as ColumnId);
              change({ ...q, ...primary(selected) });
            }}
          >
            {q.subject === "team" &&
              !q.min_attempts &&
              (q.basis ?? "game") === "game" && (
                <option value="record">Record (W–L)</option>
              )}
            {options.map((k) => (
              <option
                disabled={
                  !!q.min_attempts &&
                  attemptField(q.metric) !== attemptField(catalog[k].metric)
                }
                value={
                  catalog[k].calculation === "total" ? k : catalog[k].metric
                }
                key={k}
              >
                {titleFor(k)}
              </option>
            ))}
          </select>
        </label>
      )}
      {keys.length > 0 &&
        keys.length < 20 &&
        remaining.length > 0 &&
        canUseLine(q) && (
          <label>
            Add a measure
            <select
              aria-label="Add a measure"
              value=""
              onChange={(e) => {
                if (e.target.value)
                  change(
                    withMeasures(q, [...keys, e.target.value as ColumnId]),
                  );
              }}
            >
              <option value="">Choose a measure…</option>
              {remaining.map(option)}
            </select>
          </label>
        )}
    </>
  );
}

function explanation(q: GameRequest, c: Column, row: ResultRow) {
  const sample = row.sample;
  const key = c.key as ColumnId;
  const calc = q.analysis ? catalog[key].calculation : q.calculation;
  const unit = q.subject === "team" ? "team game" : "appearance";
  if (calc === "record" || c.metric === "win_pct")
    return (
      (sample.wins ?? "—") +
      " wins · " +
      (sample.losses ?? "—") +
      " losses · " +
      display(c.get(row), "win_pct")
    );
  if (calc === "rate") {
    const [n, d] = q.analysis
      ? (row.rate_inputs?.[key] ?? [])
      : [sample.numerator, sample.denominator];
    return (
      c.title + " · " + (n ?? "—") + " ÷ " + (d ?? "—") + " = " + c.show(row)
    );
  }
  const total = q.analysis ? sample.totals?.[c.metric] : sample.total;
  if (calc === "total") return c.title + " · " + c.show(row);
  return (
    (total ?? "—") +
    " " +
    gameLabel(c.metric) +
    " ÷ " +
    sample.performances +
    " " +
    unit +
    (sample.performances === 1 ? "" : "s") +
    " = " +
    c.show(row) +
    " " +
    c.title
  );
}

export function SplitBasis({
  q,
  row,
  columns,
}: {
  q: GameRequest;
  row: ResultRow;
  columns: Column[];
}) {
  return (
    <>
      {columns.map((c) => (
        <span key={c.key} className="measureBasis">
          {explanation(q, c, row)}
        </span>
      ))}
    </>
  );
}
