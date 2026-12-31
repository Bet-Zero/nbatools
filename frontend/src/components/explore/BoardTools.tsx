import { useEffect, useEffectEvent, useState } from "react";
import { pageSizes } from "../../hooks/preferences";
import Icon from "./Icon";
import "./leader.css";
export default function BoardTools({
  size,
  resize,
  find,
  filter,
  noun,
  count,
  needMore,
  more,
  index,
  focusMatch,
}: {
  size: number;
  resize: (n: number) => void;
  find: string;
  filter: (s: string) => void;
  noun: string;
  count: number;
  needMore: boolean;
  more: () => void;
  index: number;
  focusMatch: () => void;
}) {
  const [open, show] = useState(!!find);
  const load = useEffectEvent(more);
  // Typing a partial name shouldn't keep restarting a long collection.
  useEffect(() => {
    if (!needMore || !find.trim() || index >= 0) return;
    const timer = setTimeout(() => load(), 350);
    return () => clearTimeout(timer);
  }, [needMore, find, index]);
  function close() {
    show(false);
    filter("");
  }
  return (
    <>
      <div className="leaderTools">
        <label>
          {size} rows <Icon name="down" size={13} />
          <select
            aria-label="Rows per page"
            value={size}
            onChange={(e) => resize(Number(e.target.value))}
          >
            {[...new Set([...pageSizes, size])]
              .sort((a, b) => a - b)
              .map((n) => (
                <option key={n} value={n}>
                  {n} rows
                </option>
              ))}
          </select>
        </label>
        <small>
          {count} {noun}s
        </small>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => (open ? close() : show(true))}
        >
          <Icon name="search" size={16} /> Find
        </button>
      </div>
      {open && (
        <form
          className="leaderFind"
          onSubmit={(e) => {
            e.preventDefault();
            if (index >= 0) focusMatch();
          }}
        >
          <input
            type="search"
            autoFocus
            aria-label="Find within results"
            placeholder={
              noun === "team" ? "Team name or code" : "Player name or team code"
            }
            value={find}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                close();
              }
            }}
            onChange={(e) => filter(e.target.value)}
          />
          {index >= 0 && (
            <button type="submit" aria-label="Jump to match">
              Go
            </button>
          )}
          <button type="button" onClick={close}>
            Done
          </button>
        </form>
      )}
    </>
  );
}
