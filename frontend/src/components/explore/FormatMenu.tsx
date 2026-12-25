import { useContext, useState, type ReactNode } from "react";
import { Settings, cards } from "../../hooks/preferences";
import type { SearchStep } from "../../hooks/useSearch";
import { families } from "./split";
import { Sheet } from "./Controls";
import Icon from "./Icon";
import "./options.css";

type StyleProps = {
  card: string;
  style: (s: string) => void;
  canCompare: boolean;
};

function StyleChoices({ card, style, canCompare }: StyleProps) {
  const { prefs, update } = useContext(Settings);
  const [prior, undo] = useState("");
  const unavailable = card === "Comparison" && !canCompare;
  return (
    <div className="styleChoices">
      <h3>Answer card</h3>
      <div className="optionGrid" role="group" aria-label="Answer card">
        {cards.map((k) => (
          <button
            type="button"
            key={k}
            aria-pressed={(unavailable ? "Classic" : card) === k}
            disabled={k === "Comparison" && !canCompare}
            onClick={() => {
              if (k !== card) {
                undo(card);
                style(k);
              }
            }}
          >
            {k}
          </button>
        ))}
      </div>
      <div className="choiceFoot">
        {unavailable ? (
          <small>
            Comparison needs two comparable samples. Your default is unchanged.
          </small>
        ) : prefs.card === card ? (
          <small>{card} is your default.</small>
        ) : (
          <button
            type="button"
            className="textAction"
            onClick={() => update({ card })}
          >
            Make {card} my default
          </button>
        )}
        {prior && (
          <button
            type="button"
            onClick={() => {
              style(prior);
              undo("");
            }}
          >
            Undo style
          </button>
        )}
      </div>
    </div>
  );
}

export default function FormatMenu({
  summary,
  steps,
  close,
  quick,
  back,
  edit,
  manage,
  children,
  table,
  ...choice
}: StyleProps & {
  summary: string;
  steps: SearchStep[];
  close: () => void;
  quick: () => void;
  back?: () => void;
  edit: () => void;
  manage?: ReactNode;
  children?: ReactNode;
  table?: {
    family: string;
    select: (s: string) => void;
    mine: () => void;
  };
}) {
  const [timeline, show] = useState(false);
  const prior = steps.find((s) => s.previous && !s.current);
  if (timeline)
    return (
      <Sheet
        key="steps"
        title="Search steps"
        close={close}
        action="Close"
        className="answerOptions"
      >
        <div className="sheetBody">
          <small>Choose an answer to continue from there.</small>
          <ol className="answerSteps">
            {steps.map((s, i) => (
              <li key={i}>
                <button
                  type="button"
                  data-step={i}
                  disabled={s.current}
                  aria-current={s.current ? "step" : undefined}
                  onClick={() => {
                    close();
                    s.go();
                  }}
                >
                  <span>{String(i + 1).padStart(2, "0")}</span>
                  <span>
                    {s.title}
                    {s.current && <small>Current answer</small>}
                  </span>
                  {s.value && <b>{s.value}</b>}
                </button>
              </li>
            ))}
          </ol>
          <button
            type="button"
            className="textAction"
            onClick={() => show(false)}
          >
            Answer options
          </button>
        </div>
      </Sheet>
    );
  return (
    <Sheet
      key="format"
      title="Answer options"
      close={close}
      action="Close"
      className="answerOptions"
    >
      <div className="sheetBody">
        <small>{summary}</small>
        <div className="optionRows">
          <button type="button" onClick={quick}>
            Quick edit <Icon name="forward" size={16} />
          </button>
          {steps.length > 0 && (
            <button
              type="button"
              onClick={() => show(true)}
              aria-label="Search steps"
            >
              Search steps{" "}
              <span>
                {steps.length} answers <Icon name="forward" size={15} />
              </span>
            </button>
          )}
          {back && (
            <button
              type="button"
              onClick={() => {
                close();
                back();
              }}
              aria-label="Previous answer"
            >
              Previous answer{" "}
              <span>
                {prior?.value} <Icon name="forward" size={15} />
              </span>
            </button>
          )}
        </div>
        <StyleChoices {...choice} />
        {table && (
          <details className="optionDetails">
            <summary>
              Table columns <span>{table.family}</span>
            </summary>
            <div className="optionGrid">
              {Object.keys(families).map((k) => (
                <button
                  type="button"
                  key={k}
                  aria-pressed={table.family === k}
                  onClick={() => table.select(k)}
                >
                  {k}
                </button>
              ))}
              <button
                type="button"
                onClick={table.mine}
                aria-pressed={table.family === "Mine"}
              >
                Mine <Icon name="edit" size={14} />
              </button>
            </div>
          </details>
        )}
        <div className="optionRows">
          <button
            type="button"
            onClick={() => {
              close();
              edit();
            }}
          >
            Guided search <Icon name="forward" size={16} />
          </button>
        </div>
        {manage && (
          <div
            className="manageOptions"
            onClick={(e) => {
              if (e.target instanceof Element && e.target.closest("button"))
                close();
            }}
          >
            {manage}
          </div>
        )}
        {children}
      </div>
    </Sheet>
  );
}
