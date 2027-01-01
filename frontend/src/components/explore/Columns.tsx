import { useState } from "react";
import { Sheet } from "./Controls";
import Icon from "./Icon";
import { families, labels } from "./split";
import { definition } from "./boardColumns";

const groups = ["Traditional", "Shooting", "Advanced"];
const available = groups.flatMap((group) => families[group]);
const title = (key: string) => labels[key] || key.toUpperCase() + "/G";

export default function Columns({
  featured = [],
  record = false,
  options = available,
  initial,
  apply,
  cancel,
}: {
  featured?: { metric: string; title: string }[];
  record?: boolean;
  options?: string[];
  initial: string[];
  apply: (columns: string[]) => void;
  cancel: () => void;
}) {
  const [draft, select] = useState(() =>
    initial.filter((key) => options.includes(key)),
  );
  const [ordering, order] = useState(false);
  // A requested column stays first even if its metric is also in Mine.
  // Keep that saved choice for other questions, e.g. PPG on an APG table.
  const optional = (key: string) =>
    record || !featured.some((c) => c.metric === key);
  const cols = draft.filter(optional);
  const fixed = new Intl.ListFormat("en").format(
    new Set(["GP", ...featured.map((c) => c.title)]),
  );
  function move(index: number, direction: number) {
    const a = draft.indexOf(cols[index]),
      b = draft.indexOf(cols[index + direction]);
    if (a < 0 || b < 0) return;
    const next = [...draft];
    [next[a], next[b]] = [next[b], next[a]];
    select(next);
  }
  const editing = ordering && cols.length >= 2;
  return (
    <Sheet
      title="My columns"
      className="columnPicker"
      close={cancel}
      confirm={
        <button
          type="button"
          aria-label="Apply columns"
          onClick={() => apply(draft)}
        >
          Apply
        </button>
      }
    >
      <div className="sheetBody">
        <p>
          {featured.length
            ? fixed + (fixed === "GP" ? " stays first. " : " stay first. ")
            : ""}
          {editing
            ? "Use the arrows to change the order."
            : "Pick stats in the order you want them to appear."}
        </p>
        {editing ? (
          <ol className="columnOrder">
            {cols.map((k, i) => (
              <li key={k}>
                <span>{i + 1}</span>
                <strong>{title(k)}</strong>
                <button
                  type="button"
                  aria-label={"Move " + title(k) + " up"}
                  disabled={!i}
                  onClick={() => move(i, -1)}
                >
                  <Icon name="up" size={17} />
                </button>
                <button
                  type="button"
                  aria-label={"Move " + title(k) + " down"}
                  disabled={i === cols.length - 1}
                  onClick={() => move(i, 1)}
                >
                  <Icon name="down" size={17} />
                </button>
              </li>
            ))}
          </ol>
        ) : (
          groups.map((group) => {
            const items = families[group].filter(
              (key) => options.includes(key) && optional(key),
            );
            if (!items.length) return null;
            return (
              <section key={group}>
                <h3>{group}</h3>
                <div className="statButtons">
                  {items.map((k) => {
                    const i = cols.indexOf(k);
                    return (
                      <button
                        key={k}
                        type="button"
                        title={definition(k, "average")}
                        aria-label={title(k)}
                        aria-description={
                          i >= 0
                            ? "Column " + (i + 1) + " after the featured stats"
                            : definition(k, "average")
                        }
                        aria-pressed={i >= 0}
                        onClick={() =>
                          select(
                            i < 0
                              ? [...draft, k]
                              : draft.filter((m) => m !== k),
                          )
                        }
                      >
                        {title(k)}
                        <span aria-hidden="true">{i < 0 ? "+" : i + 1}</span>
                      </button>
                    );
                  })}
                </div>
              </section>
            );
          })
        )}
      </div>
      <div className="columnActions">
        <button
          type="button"
          onClick={() => {
            select(families.Compact.filter((k) => options.includes(k)));
            order(false);
          }}
        >
          Reset
        </button>
        <button
          type="button"
          aria-pressed={editing}
          disabled={cols.length < 2}
          onClick={() => order(!ordering)}
        >
          {editing ? "Pick stats" : "Reorder"}
        </button>
        <button
          type="button"
          onClick={() => {
            select([]);
            order(false);
          }}
        >
          Clear all
        </button>
      </div>
    </Sheet>
  );
}
