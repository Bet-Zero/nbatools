import { isDefinition } from "../lib/definitionText";
import { useSuggestions, type Ambiguity } from "./explore/suggestions";
import {
  Fragment,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  forwardRef,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import Art from "./explore/Art";
import Icon from "./explore/Icon";
import styles from "./QueryBar.module.css";

interface Props {
  ambiguity?: Ambiguity;
  recent?: string[];
  suggestOnFocus?: boolean;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (query: string) => void;
  onHistoryPrevious?: () => boolean;
  onHistoryNext?: () => boolean;
  disabled: boolean;
  busy?: boolean;
  label?: string;
  actionLabel?: string;
}

const headings = {
  Player: "Players",
  Team: "Teams",
  Question: "Suggested searches",
  Recent: "Recent searches",
};

function Completion({ label, draft }: { label: string; draft: string }) {
  const prefix = draft.trim();
  return prefix && label.toLowerCase().startsWith(prefix.toLowerCase()) ? (
    <>
      {label.slice(0, prefix.length)}
      <strong>{label.slice(prefix.length)}</strong>
    </>
  ) : (
    label
  );
}

const QueryBar = forwardRef<HTMLTextAreaElement, Props>(function QueryBar(
  {
    ambiguity,
    recent = [],
    suggestOnFocus = true,
    value,
    onChange,
    onSubmit,
    onHistoryPrevious,
    onHistoryNext,
    disabled,
    busy = false,
    label = "Ask an NBA question",
    actionLabel = "Query",
  },
  ref,
) {
  const field = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => field.current!, []);
  const composing = useRef(false);
  const [cursor, move] = useState(0);
  const [show, open] = useState(false);
  const [selected, highlight] = useState("");
  const [dismissed, dismiss] = useState("");
  const definition = isDefinition(value);
  const suggestions = useSuggestions(
    value,
    cursor,
    (show || (!!ambiguity && dismissed !== value)) &&
      (suggestOnFocus || !!value.trim()) &&
      !busy &&
      !definition &&
      !disabled,
    ambiguity,
  );
  const prior = new Set(
    suggestions.length && !value.trim() ? recent.slice(0, 3) : [],
  );
  const choices: typeof suggestions = prior.size
    ? [
        ...[...prior].map((text) => ({
          label: text,
          text,
          kind: "Recent" as const,
        })),
        ...suggestions.filter((c) => !prior.has(c.text)),
      ]
    : suggestions;
  const mention = ambiguity && choices[0]?.replaced;
  // A delayed identity response may move an already selected question.
  const active = choices.findIndex((c) => c.label === selected);
  useEffect(() => {
    if (active >= 0)
      document
        .getElementById("choice-" + active)
        ?.scrollIntoView?.({ block: "nearest" });
  }, [active, selected]);

  function close() {
    open(false);
    highlight("");
    dismiss(value);
  }
  function focusAt(caret: number) {
    requestAnimationFrame(() => {
      field.current?.focus();
      field.current?.setSelectionRange(caret, caret);
      move(caret);
      open(false);
    });
  }
  function choose(index: number, fill = false) {
    const choice = choices[index];
    if (!choice || composing.current || disabled || busy) return;
    close();
    onChange(choice.text);
    if (choice.caret == null && !fill) onSubmit(choice.text);
    else focusAt(choice.caret ?? choice.text.length);
  }
  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (composing.current) return;
    // Dismissing completions before submit must not suppress a new
    // clarification returned by the server for this very same wording.
    open(false);
    highlight("");
    dismiss("");
    const q = value.trim();
    if (q && !busy && !disabled) onSubmit(q);
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (composing.current || e.nativeEvent.isComposing || e.keyCode === 229)
      return;
    if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;

    if (choices.length) {
      if (e.key === "Escape") {
        e.preventDefault();
        close();
        return;
      }
      if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        e.preventDefault();
        const next =
          e.key === "ArrowDown"
            ? (active + 1) % choices.length
            : active <= 0
              ? choices.length - 1
              : active - 1;
        highlight(choices[next].label);
        return;
      }
      if (e.key === "Enter" && active >= 0) {
        e.preventDefault();
        choose(active);
        return;
      }
    }
    if (e.key === "Enter") {
      e.preventDefault();
      e.currentTarget.form?.requestSubmit();
      return;
    }
    if (e.key === "Escape" && show && value) {
      e.preventDefault();
      close();
      return;
    }

    if (e.currentTarget.selectionStart !== e.currentTarget.selectionEnd) {
      return;
    }

    if (e.key === "ArrowUp" && onHistoryPrevious?.()) {
      e.preventDefault();
      return;
    }

    if (e.key === "ArrowDown" && onHistoryNext?.()) {
      e.preventDefault();
    }
  }

  return (
    <form
      className={styles.queryBar}
      onSubmit={handleSubmit}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) {
          open(false);
          highlight("");
        }
      }}
    >
      <div className={styles.queryIntro}>
        <span role="status">
          {choices.length > 0 &&
            choices.length +
              " suggestions. Use arrow keys to choose, Enter to select or Escape to dismiss."}
        </span>
        <label className={styles.label} htmlFor="nba-query-input">
          {label}
        </label>
      </div>
      {definition && (
        <p className={styles.definition}>
          Editable definition · Keep field names, order and grouping. Shift +
          Enter adds a line.
        </p>
      )}
      <div className={styles.inputWrapper}>
        <Icon name="search" size={18} />
        <textarea
          id="nba-query-input"
          ref={field}
          rows={definition ? 10 : 1}
          value={value}
          role="combobox"
          aria-autocomplete="list"
          aria-controls={choices.length ? "suggested" : undefined}
          aria-expanded={!!choices.length}
          aria-activedescendant={
            choices[active] ? "choice-" + active : undefined
          }
          onFocus={(e) => {
            move(e.target.selectionStart);
            // Restoring focus after Saved or a dialog must not look up names.
            open(suggestOnFocus && !value.trim());
          }}
          onClick={() => {
            if (value.trim() && !busy && !composing.current) open(true);
          }}
          onSelect={(e) => move(e.currentTarget.selectionStart)}
          onCompositionStart={() => {
            composing.current = true;
            highlight("");
            open(false);
          }}
          onCompositionEnd={() => {
            composing.current = false;
            open(true);
          }}
          onChange={(e) => {
            dismiss("");
            move(e.target.selectionStart);
            highlight("");
            open(
              !composing.current && !(e.nativeEvent as InputEvent).isComposing,
            );
            onChange(e.target.value);
          }}
          onKeyDown={handleKeyDown}
          placeholder="Ask an NBA question"
          enterKeyHint="search"
          autoComplete="off"
          disabled={disabled}
        />
        {value && !disabled && (
          <button
            type="button"
            className={styles.clearButton}
            onClick={() => {
              close();
              onChange("");
              focusAt(0);
            }}
            aria-label="Clear query"
          >
            <Icon name="clear" size={17} />
          </button>
        )}
        <button
          type="submit"
          className={styles.submitButton}
          disabled={disabled || busy || !value.trim()}
          aria-label={disabled ? "Running…" : busy ? "Searching…" : actionLabel}
          title={actionLabel}
        >
          <Icon name="submit" size={21} />
        </button>
      </div>
      {!!choices.length && (
        <>
          <div
            className={ambiguity ? styles.clarify : undefined}
            data-clarification={ambiguity ? true : undefined}
          >
            <div className={styles.listHeader}>
              {ambiguity ? "One question" : headings[choices[0].kind]}
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  field.current?.focus();
                  close();
                }}
              >
                Cancel
              </button>
            </div>
            {ambiguity && (
              <div className={styles.choosePlayer}>
                <h2>{mention ? "Which " + mention + "?" : "Which player?"}</h2>
                <p>
                  Pick a player to fill in the name and keep the rest of your
                  question.
                </p>
              </div>
            )}
            <div
              className={styles.suggestions}
              id="suggested"
              role="listbox"
              onMouseDown={(e) => e.preventDefault()}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault();
                  field.current?.focus();
                  close();
                }
              }}
              aria-label={ambiguity ? "Choose a player" : "Suggestions"}
            >
              {choices.map((c, i) => (
                <Fragment key={c.label}>
                  {i > 0 && !ambiguity && choices[i - 1].kind !== c.kind && (
                    <div className={styles.group} role="presentation">
                      {headings[c.kind]}
                    </div>
                  )}
                  <div
                    role="option"
                    aria-selected={active === i}
                    id={"choice-" + i}
                  >
                    <button
                      type="button"
                      className={styles.choice}
                      onClick={() => choose(i)}
                    >
                      {c.name ? (
                        <span className={styles.initials} aria-hidden="true">
                          <Art
                            team={c.team}
                            person={c.person}
                            kind={c.person ? "thumbnail" : "mark"}
                            label={
                              c.person
                                ? c.name
                                    .split(" ")
                                    .slice(0, 2)
                                    .map((s) => s[0])
                                    .join("")
                                : c.team
                            }
                          />
                        </span>
                      ) : (
                        <Icon
                          name={c.kind === "Recent" ? "recent" : "search"}
                          size={16}
                        />
                      )}
                      <span>
                        {c.name ?? <Completion label={c.label} draft={value} />}
                        {c.detail && <small>{c.detail}</small>}
                      </span>
                    </button>
                    {c.caret != null ? (
                      <span className={styles.insert} aria-hidden="true">
                        <Icon name="fill" size={17} />
                      </span>
                    ) : (
                      <button
                        type="button"
                        aria-label={"Fill " + c.text}
                        onClick={() => choose(i, true)}
                      >
                        <Icon name="fill" size={18} />
                      </button>
                    )}
                  </div>
                </Fragment>
              ))}
            </div>
          </div>
        </>
      )}
    </form>
  );
});

export default QueryBar;
