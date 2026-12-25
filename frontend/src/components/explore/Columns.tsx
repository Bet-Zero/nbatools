import { useState } from "react";
import { labels } from "./split";
export default function Columns({
  options,
  initial,
  apply,
  cancel,
}: {
  options: string[];
  initial: string[];
  apply: (columns: string[]) => void;
  cancel: () => void;
}) {
  const [cols, select] = useState(initial.filter((k) => options.includes(k)));
  function move(index: number, direction: number) {
    const next = [...cols];
    next.splice(index + direction, 0, ...next.splice(index, 1));
    select(next);
  }
  return (
    <div className="columnPicker">
      <small>The featured measure always comes first.</small>
      {[...cols, ...options.filter((k) => !cols.includes(k))].map((k) => {
        const i = cols.indexOf(k);
        return (
          <div
            data-picked={i >= 0 || undefined}
            key={k}
            className="columnOption"
          >
            <label>
              <input
                type="checkbox"
                checked={i >= 0}
                onChange={() =>
                  select(i >= 0 ? cols.filter((c) => c !== k) : [...cols, k])
                }
              />
              {labels[k] || k.toUpperCase() + "/G"}
            </label>
            {i >= 0 && (
              <div>
                <button
                  aria-label={"Move " + k + " up"}
                  disabled={!i}
                  onClick={() => move(i, -1)}
                >
                  ↑
                </button>
                <button
                  aria-label={"Move " + k + " down"}
                  disabled={i === cols.length - 1}
                  onClick={() => move(i, 1)}
                >
                  ↓
                </button>
              </div>
            )}
          </div>
        );
      })}
      <div className="columnActions">
        <button className="primaryAction" onClick={() => apply(cols)}>
          Apply columns
        </button>
        <button onClick={() => select(["pts", "reb", "ast"])}>
          Reset columns
        </button>
        <button onClick={cancel}>Cancel</button>
      </div>
    </div>
  );
}
