import { localTitle, localScope } from "../storage/question";
import { useState } from "react";
import type { QueryHistoryEntry } from "../api/types";
import Icon from "./explore/Icon";
import { normalizeDisplayMode, type DisplayModeInput } from "../displayMode";
import "./explore/library.css";

interface Props {
  entries: QueryHistoryEntry[];
  onSelect: (item: QueryHistoryEntry) => void;
  onEdit: (item: QueryHistoryEntry) => void;
  total?: number;
  home?: boolean;
  saved?: (item: QueryHistoryEntry) => boolean;
  onClear: () => void;
  onDelete?: (id: number) => void;
  onSave?: (item: QueryHistoryEntry) => void;
  displayMode?: DisplayModeInput;
}

function statusLabel(status: string): string {
  if (status === "ok") return "Successful query";
  if (status === "no_result") return "No-result query";
  return "Failed query";
}

function day(ts: number) {
  const d = new Date(ts);
  if (new Date().toDateString() === d.toDateString()) return "Today";
  return d.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    ...(new Date().getFullYear() === d.getFullYear()
      ? {}
      : { year: "numeric" }),
  });
}
export default function QueryHistory({
  entries,
  onSelect,
  onEdit,
  total = entries.length,
  onClear,
  onDelete,
  onSave,
  displayMode,
  home = false,
  saved,
}: Props) {
  const [confirm, setConfirm] = useState(false);
  const isDebugMode = normalizeDisplayMode(displayMode) === "debug";

  const visible = home ? entries.slice(0, 4) : entries;
  return (
    <div className="searchList recentList">
      {home && visible.length > 0 && <h3>Recent</h3>}
      {!visible.length && (
        <div className="searchEmpty">
          {total ? "No matching searches." : "No recent searches."}
        </div>
      )}
      {visible.map((item, i) => {
        const title = localTitle(item),
          isSaved = saved?.(item);
        return (
          <div key={item.id}>
            {!home &&
              (!i || day(item.timestamp) !== day(visible[i - 1].timestamp)) && (
                <h3>{day(item.timestamp)}</h3>
              )}
            <div className="searchEntry">
              <span
                className="entryIcon"
                role="img"
                aria-label={statusLabel(item.result_status)}
                title={new Date(item.timestamp).toLocaleString()}
              >
                <Icon name="recent" size={16} />
              </span>
              <button
                type="button"
                className="entryMain"
                aria-label={"Run history query from label: " + title}
                title="Run history query"
                onClick={() => onSelect(item)}
              >
                <b>{title}</b>
                {!home && item.lastScope && (
                  <small title={item.lastScope}>{localScope(item)}</small>
                )}
                {item.result_status !== "ok" && (
                  <small>
                    {item.result_status === "no_result"
                      ? "No matches"
                      : "Search failed"}
                  </small>
                )}
                {isDebugMode && item.query_class && (
                  <small>{item.query_class}</small>
                )}
                {isDebugMode && item.route && <small>{item.route}</small>}
              </button>
              {!home && onSave && (
                <button
                  type="button"
                  className="entryAction"
                  aria-label={"Save history query: " + title}
                  aria-pressed={!!isSaved}
                  title={isSaved ? "Already saved" : "Save"}
                  onClick={() => onSave(item)}
                >
                  <Icon name="bookmark" size={17} filled={isSaved} />
                </button>
              )}
              <button
                type="button"
                className="entryAction"
                aria-label={"Edit history query: " + title}
                title="Edit history query"
                onClick={() => onEdit(item)}
              >
                <Icon name={home ? "fill" : "edit"} size={16} />
              </button>
              {!home && onDelete && (
                <button
                  type="button"
                  className="entryAction"
                  aria-label={"Remove history query: " + title}
                  title="Remove"
                  onClick={() => onDelete(item.id)}
                >
                  <Icon name="clear" size={16} />
                </button>
              )}
            </div>
          </div>
        );
      })}
      {!home && total > 0 && (
        <div className="clearRecent">
          <button
            type="button"
            aria-label={confirm ? "Confirm clear history" : "Clear history"}
            onClick={() => {
              if (confirm) onClear();
              setConfirm(!confirm);
            }}
          >
            {confirm ? "Confirm clear" : "Clear recent searches"}
          </button>
          {confirm && (
            <p role="status">
              Clear all {total} recent searches, including hidden ones?{" "}
              <button type="button" onClick={() => setConfirm(false)}>
                Cancel
              </button>
            </p>
          )}
        </div>
      )}
    </div>
  );
}
